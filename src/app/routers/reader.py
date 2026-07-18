"""
routers/reader.py — 智能阅读器模块 API
书架管理、EPUB 内容提取、批注、阅读会话、AI 问答、AI 解析、难词标注、评论、导入导出
"""

from fastapi import APIRouter, Request, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
import database as db
from vocab_data import VOCAB_LEVELS, get_vocab_set
import json
import os
import re
import shutil

router = APIRouter(prefix="/api/reader", tags=["reader"])


# ─── 书架管理 ─────────────────────────────────────────────

@router.get("/books")
async def list_books(request: Request, search: str = None, status: str = None):
    """获取书架列表"""
    return await db.get_books(search=search, status=status)


@router.post("/books/import")
async def import_book(request: Request, file: UploadFile = File(...)):
    """导入 EPUB 文件到书架"""
    epub_service = request.app.state.epub_service

    try:
        file_bytes = await file.read()
        filename = file.filename or "imported.epub"
        result = epub_service.import_epub(file_bytes, filename)

        book_id = await db.add_book(
            title=result["title"],
            author=result["author"],
            file_path=result["file_path"],
            cover_path=result.get("cover_path", ""),
            metadata=result.get("metadata", {}),
            total_chars=result.get("total_chars", 0),
        )

        return {
            "ok": True,
            "book_id": book_id,
            "title": result["title"],
            "author": result["author"],
            "total_chars": result["total_chars"],
        }
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})


@router.get("/books/{book_id}")
async def get_book(book_id: int):
    """获取单本书详情"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})
    return book


@router.delete("/books/{book_id}")
async def delete_book(request: Request, book_id: int):
    """删除书籍（含磁盘文件）"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    # Delete file from disk with path traversal protection
    file_path = book.get("file_path", "")
    if file_path:
        epub_service = request.app.state.epub_service
        epub_dir = os.path.realpath(str(epub_service.epub_dir))
        real_path = os.path.realpath(file_path)
        if real_path.startswith(epub_dir):
            try:
                os.remove(real_path)
            except OSError:
                pass

    # Delete cover from disk
    cover_path = book.get("cover_path", "")
    if cover_path:
        try:
            os.remove(cover_path)
        except OSError:
            pass

    await db.delete_book(book_id)
    return {"ok": True}


@router.put("/books/{book_id}")
async def update_book(book_id: int, payload: dict):
    """更新书籍信息（进度、位置等）"""
    allowed = {}
    if "progress" in payload:
        allowed["progress"] = payload["progress"]
    if "current_cfi" in payload:
        allowed["current_cfi"] = payload["current_cfi"]
    if "status" in payload:
        allowed["status"] = payload["status"]
    if "title" in payload:
        allowed["title"] = payload["title"]
    if allowed:
        await db.update_book(book_id, **allowed)
    return {"ok": True}


# ─── 内容服务 ─────────────────────────────────────────────

@router.get("/books/{book_id}/content")
async def get_book_content(book_id: int):
    """返回 EPUB 文件供前端阅读"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    file_path = book.get("file_path", "")
    if not file_path or not os.path.isfile(file_path):
        return JSONResponse(status_code=404, content={"error": "EPUB file not found on disk"})

    return FileResponse(file_path, media_type="application/epub+zip", filename=os.path.basename(file_path))


@router.get("/books/{book_id}/cover")
async def get_book_cover(book_id: int):
    """返回封面图片"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    cover_path = book.get("cover_path", "")
    if not cover_path or not os.path.isfile(cover_path):
        return JSONResponse(status_code=404, content={"error": "Cover image not found"})

    return FileResponse(cover_path, media_type="image/jpeg")


@router.get("/books/{book_id}/chapters")
async def get_chapters(request: Request, book_id: int):
    """获取章节列表"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    epub_service = request.app.state.epub_service
    file_path = book.get("file_path", "")
    if not file_path or not os.path.isfile(file_path):
        return JSONResponse(status_code=404, content={"error": "EPUB file not found on disk"})

    chapters = epub_service.get_chapters(file_path)
    return chapters


# ─── 阅读会话 ─────────────────────────────────────────────

@router.post("/books/{book_id}/sessions")
async def add_reading_session(book_id: int, payload: dict):
    """记录一次阅读会话"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    duration_seconds = payload.get("duration_seconds", 0)
    pages_read = payload.get("pages_read", 0)
    chars_read = payload.get("chars_read", 0)

    await db.add_reading_session(
        book_id=book_id,
        duration_seconds=duration_seconds,
        pages_read=pages_read,
        chars_read=chars_read,
    )
    return {"ok": True}


# ─── 批注 ─────────────────────────────────────────────────

@router.get("/books/{book_id}/annotations")
async def list_annotations(book_id: int, type: str = None):
    """获取书籍批注列表"""
    return await db.get_annotations(book_id, ann_type=type)


@router.post("/books/{book_id}/annotations")
async def add_annotation(book_id: int, payload: dict):
    """添加批注"""
    ann_type = payload.get("type", "highlight")
    cfi_range = payload.get("cfi_range", "")
    chapter = payload.get("chapter", "")
    content = payload.get("content", "")
    color = payload.get("color", "#fdcb6e")

    ann_id = await db.add_annotation(
        book_id=book_id,
        ann_type=ann_type,
        chapter=chapter,
        cfi_range=cfi_range,
        content=content,
        color=color,
    )
    return {"ok": True, "id": ann_id}


@router.put("/annotations/{ann_id}")
async def update_annotation(ann_id: int, payload: dict):
    """更新批注"""
    allowed = {}
    if "content" in payload:
        allowed["content"] = payload["content"]
    if "color" in payload:
        allowed["color"] = payload["color"]
    if allowed:
        await db.update_annotation(ann_id, **allowed)
    return {"ok": True}


@router.delete("/annotations/{ann_id}")
async def remove_annotation(ann_id: int):
    """删除批注"""
    await db.delete_annotation(ann_id)
    return {"ok": True}


# ─── AI 问答（支持对话历史） ──────────────────────────────

@router.post("/books/{book_id}/chat")
async def chat_with_book(request: Request, book_id: int, payload: dict):
    """基于书籍内容的 AI 智能问答，支持对话历史上下文"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    question = payload.get("question", "").strip()
    if not question:
        return JSONResponse(status_code=400, content={"error": "question is required"})

    epub_service = request.app.state.epub_service
    ai_gateway = request.app.state.ai_gateway

    file_path = book.get("file_path", "")
    if not file_path or not os.path.isfile(file_path):
        return JSONResponse(status_code=404, content={"error": "EPUB file not found on disk"})

    context = epub_service.get_context_for_question(file_path, question)
    title = book.get("title", "Unknown")
    author = book.get("author", "Unknown")

    system_prompt = (
        f"你是一位专业的读书助手。用户正在阅读《{title}》（作者：{author}）。\n"
        f"请根据以下书籍内容节选来回答用户的问题。如果节选内容中没有相关信息，"
        f"请诚实说明，并给出你基于该书主题的一般性建议。\n\n"
        f"--- 书籍内容节选 ---\n{context}\n--- 节选结束 ---\n\n"
        f"请用中文回答，条理清晰，引用具体内容时注明来源章节。"
    )

    # 支持对话历史
    conversation_id = payload.get("conversation_id")
    history = []
    if conversation_id:
        conv = await db.get_chat_conversation(conversation_id)
        if conv:
            history = conv.get("messages", [])

    messages = [{"role": "system", "content": system_prompt}]
    # 追加历史对话（不含system，最近10轮）
    for msg in history[-20:]:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})

    result = await ai_gateway.chat(messages, module="reader")
    answer = result.get("text", "")

    # 保存对话
    new_user_msg = {"role": "user", "content": question}
    new_assistant_msg = {"role": "assistant", "content": answer}
    if conversation_id:
        history.append(new_user_msg)
        history.append(new_assistant_msg)
        await db.update_chat_messages(conversation_id, history)
    else:
        conv_title = question[:20] if len(question) > 20 else question
        conversation_id = await db.add_chat_conversation(book_id, title=conv_title)
        await db.update_chat_messages(conversation_id, [new_user_msg, new_assistant_msg])

    chapters = epub_service.get_chapters(file_path)
    sources = [{"chapter": ch["title"], "index": ch["index"]} for ch in chapters[:5] if ch.get("char_count", 0) > 0]

    return {
        "answer": answer,
        "conversation_id": conversation_id,
        "sources": sources,
        "usage": {
            "prompt_tokens": result.get("prompt_tokens", 0),
            "completion_tokens": result.get("completion_tokens", 0),
            "model": result.get("model", ""),
        },
    }


# ─── 解析模板 ─────────────────────────────────────────────

@router.get("/parse-templates")
async def list_parse_templates():
    """获取所有解析模板"""
    return await db.get_parse_templates()


@router.post("/parse-templates")
async def create_parse_template(payload: dict):
    """新增自定义解析模板"""
    name = (payload.get("name") or "").strip()
    system_prompt = (payload.get("system_prompt") or "").strip()
    if not name or not system_prompt:
        return JSONResponse(status_code=400, content={"error": "name and system_prompt are required"})
    tid = await db.add_parse_template(
        name=name,
        system_prompt=system_prompt,
        description=payload.get("description", ""),
        is_builtin=0,
    )
    return {"ok": True, "id": tid}


@router.put("/parse-templates/{template_id}")
async def edit_parse_template(template_id: int, payload: dict):
    """编辑自定义模板（内置模板不可编辑）"""
    tpl = await db.get_parse_template(template_id)
    if not tpl:
        return JSONResponse(status_code=404, content={"error": "Template not found"})
    if tpl["is_builtin"]:
        return JSONResponse(status_code=403, content={"error": "Cannot edit built-in template"})
    allowed = {}
    if "name" in payload:
        allowed["name"] = payload["name"]
    if "description" in payload:
        allowed["description"] = payload["description"]
    if "system_prompt" in payload:
        allowed["system_prompt"] = payload["system_prompt"]
    if allowed:
        await db.update_parse_template(template_id, **allowed)
    return {"ok": True}


@router.delete("/parse-templates/{template_id}")
async def remove_parse_template(template_id: int):
    """删除自定义模板"""
    await db.delete_parse_template(template_id)
    return {"ok": True}


# ─── AI 解析 ──────────────────────────────────────────────

@router.post("/books/{book_id}/parse")
async def parse_book(request: Request, book_id: int, payload: dict):
    """使用指定模板对书籍进行 AI 解析"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    template_id = payload.get("template_id")
    if not template_id:
        return JSONResponse(status_code=400, content={"error": "template_id is required"})

    tpl = await db.get_parse_template(template_id)
    if not tpl:
        return JSONResponse(status_code=404, content={"error": "Template not found"})

    epub_service = request.app.state.epub_service
    ai_gateway = request.app.state.ai_gateway

    file_path = book.get("file_path", "")
    if not file_path or not os.path.isfile(file_path):
        return JSONResponse(status_code=404, content={"error": "EPUB file not found on disk"})

    # 提取全文（限制50000字符以适应上下文窗口）
    full_text = epub_service.extract_full_text(file_path, max_chars=50000)
    title = book.get("title", "Unknown")
    author = book.get("author", "Unknown")

    # 用模板的system_prompt，替换占位符
    prompt = tpl["system_prompt"].replace("{title}", title).replace("{author}", author).replace("{content}", full_text)

    result = await ai_gateway.generate_text(
        prompt=prompt,
        system_prompt="你是一位专业的书籍分析师，请根据提供的书籍内容进行深入分析。",
        max_tokens=4000,
        module="reader",
    )

    result_text = result.get("text", "")
    token_usage = {
        "prompt_tokens": result.get("prompt_tokens", 0),
        "completion_tokens": result.get("completion_tokens", 0),
        "model": result.get("model", ""),
    }

    rid = await db.add_parse_result(book_id, template_id, result_text, token_usage)

    return {
        "ok": True,
        "result_id": rid,
        "template_name": tpl["name"],
        "result_text": result_text,
        "usage": token_usage,
    }


@router.get("/books/{book_id}/parse-results")
async def get_parse_results(book_id: int):
    """获取书籍的所有解析结果"""
    return await db.get_parse_results(book_id)


@router.delete("/parse-results/{result_id}")
async def remove_parse_result(result_id: int):
    """删除某条解析结果"""
    await db.delete_parse_result(result_id)
    return {"ok": True}


# ─── 对话历史 ─────────────────────────────────────────────

@router.get("/books/{book_id}/conversations")
async def list_conversations(book_id: int):
    """获取书籍的对话列表"""
    return await db.get_chat_conversations(book_id)


@router.get("/conversations/{conv_id}")
async def get_conversation(conv_id: int):
    """获取单个对话的完整消息"""
    conv = await db.get_chat_conversation(conv_id)
    if not conv:
        return JSONResponse(status_code=404, content={"error": "Conversation not found"})
    return conv


@router.delete("/conversations/{conv_id}")
async def remove_conversation(conv_id: int):
    """删除对话"""
    await db.delete_chat_conversation(conv_id)
    return {"ok": True}


# ─── 难词标注 ─────────────────────────────────────────────

@router.post("/books/{book_id}/scan-vocab")
async def scan_vocab(request: Request, book_id: int, payload: dict):
    """扫描书籍文本，匹配词库中的难词并标注"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})

    level = payload.get("level", "cet6")
    if level not in VOCAB_LEVELS:
        return JSONResponse(status_code=400, content={"error": f"Invalid level. Choose from: {list(VOCAB_LEVELS.keys())}"})

    epub_service = request.app.state.epub_service
    file_path = book.get("file_path", "")
    if not file_path or not os.path.isfile(file_path):
        return JSONResponse(status_code=404, content={"error": "EPUB file not found on disk"})

    # 获取词汇表
    vocab_dict = get_vocab_set(level)
    if not vocab_dict:
        return JSONResponse(status_code=400, content={"error": "No vocabulary data for this level"})

    # 提取全书文本并分词
    full_text = epub_service.extract_full_text(file_path, max_chars=200000)
    words_in_text = re.findall(r'[a-zA-Z]+', full_text.lower())
    word_freq = {}
    for w in words_in_text:
        word_freq[w] = word_freq.get(w, 0) + 1

    # 匹配词库（只保留出现2次以上的词）
    matched = []
    for word, (phonetic, meaning) in vocab_dict.items():
        freq = word_freq.get(word, 0)
        if freq >= 2:
            matched.append({
                "word": word,
                "phonetic": phonetic,
                "meaning": meaning,
                "level": level,
                "frequency": freq,
            })

    # 按出现频率降序排列
    matched.sort(key=lambda x: x["frequency"], reverse=True)

    # 批量存入DB
    await db.delete_vocab_by_book(book_id)  # 先清除旧标注
    await db.add_vocab_annotations_batch(book_id, matched)

    # 重新从DB读取（带ID）
    annotations = await db.get_vocab_annotations(book_id, level=level)

    return {
        "ok": True,
        "level": level,
        "total_scanned": len(words_in_text),
        "total_matched": len(annotations),
        "vocab": annotations,
    }


@router.get("/books/{book_id}/vocab")
async def get_vocab(book_id: int, level: str = None):
    """获取书籍的难词标注列表"""
    return await db.get_vocab_annotations(book_id, level=level)


@router.delete("/vocab/{vocab_id}")
async def remove_vocab(vocab_id: int):
    """删除某条难词标注"""
    await db.delete_vocab_annotation(vocab_id)
    return {"ok": True}


# ─── 文档评论 ─────────────────────────────────────────────

@router.get("/books/{book_id}/comments")
async def list_comments(book_id: int, chapter: str = None):
    """获取书籍评论列表"""
    return await db.get_book_comments(book_id, chapter=chapter)


@router.post("/books/{book_id}/comments")
async def add_comment(book_id: int, payload: dict):
    """添加评论"""
    content = (payload.get("content") or "").strip()
    if not content:
        return JSONResponse(status_code=400, content={"error": "content is required"})
    cid = await db.add_book_comment(
        book_id=book_id,
        content=content,
        chapter=payload.get("chapter", ""),
        parent_id=payload.get("parent_id"),
    )
    return {"ok": True, "id": cid}


@router.put("/comments/{comment_id}")
async def edit_comment(comment_id: int, payload: dict):
    """编辑评论"""
    content = (payload.get("content") or "").strip()
    if not content:
        return JSONResponse(status_code=400, content={"error": "content is required"})
    await db.update_book_comment(comment_id, content)
    return {"ok": True}


@router.delete("/comments/{comment_id}")
async def remove_comment(comment_id: int):
    """删除评论"""
    await db.delete_book_comment(comment_id)
    return {"ok": True}


# ─── 导入导出 ─────────────────────────────────────────────

@router.get("/books/{book_id}/export")
async def export_book(book_id: int):
    """导出书籍的全部智读数据为 JSON"""
    data = await db.export_book_data(book_id)
    if not data:
        return JSONResponse(status_code=404, content={"error": "Book not found"})
    return data


@router.post("/books/{book_id}/import-data")
async def import_book_data_endpoint(book_id: int, payload: dict):
    """导入智读数据到指定书籍"""
    book = await db.get_book(book_id)
    if not book:
        return JSONResponse(status_code=404, content={"error": "Book not found"})
    if not payload.get("version"):
        return JSONResponse(status_code=400, content={"error": "Invalid export data format"})
    try:
        await db.import_book_data(book_id, payload)
        return {"ok": True}
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": f"Import failed: {e}"})


# ─── 阅读统计 ─────────────────────────────────────────────

@router.get("/stats")
async def reading_stats(days: int = 30):
    """获取阅读统计数据"""
    return await db.get_reading_stats(days=days)

"""
routers/reader.py — 智能阅读器模块 API
书架管理、EPUB 内容提取、批注、阅读会话、AI 问答
"""

from fastapi import APIRouter, Request, UploadFile, File
from fastapi.responses import FileResponse, JSONResponse
import database as db
import os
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


# ─── AI 问答 ──────────────────────────────────────────────

@router.post("/books/{book_id}/chat")
async def chat_with_book(request: Request, book_id: int, payload: dict):
    """基于书籍内容的 AI 智能问答"""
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

    # Retrieve relevant context from the book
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

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": question},
    ]

    result = await ai_gateway.chat(messages)
    answer = result.get("text", "")

    # Build sources from context chapters
    chapters = epub_service.get_chapters(file_path)
    sources = []
    for ch in chapters[:5]:
        if ch.get("char_count", 0) > 0:
            sources.append({"chapter": ch["title"], "index": ch["index"]})

    return {
        "answer": answer,
        "sources": sources,
        "usage": {
            "prompt_tokens": result.get("prompt_tokens", 0),
            "completion_tokens": result.get("completion_tokens", 0),
            "model": result.get("model", ""),
        },
    }


# ─── 阅读统计 ─────────────────────────────────────────────

@router.get("/stats")
async def reading_stats(days: int = 30):
    """获取阅读统计数据"""
    return await db.get_reading_stats(days=days)

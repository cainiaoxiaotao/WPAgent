"""知识摄取管道 — 用户自助导入外部知识到知识库。

支持来源:
  - 网页 URL（复用 app.web_search.page_fetcher）
  - 文件上传（PDF, DOCX, PPTX, MD, TXT）
  - 原始文本

管道: 接收 → 提取 → 分类 → 格式化 → 存储
"""

from app.knowledge_ingestion.extractor import IngestRequest, IngestResult, ingest
from app.knowledge_ingestion.classifier import classify_content
from app.knowledge_ingestion.storage import (
    list_user_knowledge,
    delete_user_knowledge,
    get_user_knowledge_dir,
)

__all__ = [
    "IngestRequest",
    "IngestResult",
    "ingest",
    "classify_content",
    "list_user_knowledge",
    "delete_user_knowledge",
    "get_user_knowledge_dir",
]

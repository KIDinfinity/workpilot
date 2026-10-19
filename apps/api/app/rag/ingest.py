import argparse
import asyncio
from collections import Counter
from pathlib import Path

from app.rag.loaders import load_dir
from app.rag.models import Document


def parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="WorkPilot ingest")
    ap.add_argument("--path", type=Path, required=True)
    ap.add_argument("--workspace", default="default")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--upload-raw", action="store_true", help="P1：原始文件上传 MinIO")
    return ap.parse_args()


def upload_raw(root: Path, workspace: str, docs: list[Document]) -> int:
    import boto3

    from app.core.config import get_settings

    s = get_settings()
    s3 = boto3.client(
        "s3",
        endpoint_url=s.minio_endpoint,
        aws_access_key_id=s.minio_access_key,
        aws_secret_access_key=s.minio_secret_key.get_secret_value(),
        region_name="us-east-1",
    )
    bucket = "workpilot-raw"
    existing = {b["Name"] for b in s3.list_buckets().get("Buckets", [])}
    if bucket not in existing:
        s3.create_bucket(Bucket=bucket)
    n = 0
    for d in docs:
        abs_path = root / d.source
        key = f"{workspace}/{d.id}/{Path(d.source).name}"
        s3.upload_file(str(abs_path), bucket, key)
        n += 1
    return n


async def main() -> None:
    a = parse_args()
    root = a.path.resolve()
    docs, dup = load_dir(root, a.workspace)
    types = Counter(d.metadata.type for d in docs)
    chars = sum(len(d.text) for d in docs)
    print(
        f"docs={len(docs)} dup_skipped={dup} chars={chars} "
        f"avg={chars // max(len(docs), 1)} types={dict(types)}"
    )
    for d in sorted(docs, key=lambda d: len(d.text))[:3]:
        print(f"  最短: {d.source} ({len(d.text)} chars)")  # 检查是否有抽取失败的空壳文档
    if a.dry_run:
        return
    if a.upload_raw:
        n = upload_raw(root, a.workspace, docs)
        print(f"uploaded={n} to MinIO bucket workpilot-raw")
    # Day16：chunk → embed → upsert


if __name__ == "__main__":
    asyncio.run(main())

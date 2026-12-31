import os
import time
import json
import logging
import requests
import pika
import boto3
from botocore.exceptions import BotoCoreError, ClientError
from pika.exceptions import AMQPConnectionError
from pika.adapters.blocking_connection import BlockingChannel
from pika.spec import Basic, BasicProperties

from app.core.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger(__name__)

STORAGE_TYPE = os.getenv("STORAGE_TYPE", "local").lower()
AWS_S3_BUCKET = os.getenv("AWS_S3_BUCKET")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
_s3_client = None


def _get_s3_client():
    """Returns a lazily initialized, reusable S3 client."""
    global _s3_client
    if _s3_client is None:
        _s3_client = boto3.client(
            "s3",
            aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
            aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
            region_name=AWS_REGION,
        )
    return _s3_client


def _build_discord_payload(data: dict) -> dict | None:
    event = data.get("event")
    if event == "PRODUCT_DELETED":
        message = (
            f"**[PRODUCT DELETED]**\n"
            f"**Tenant ID:** {data.get('tenant_id')}\n"
            f"**Item:** {data.get('product_name')} ({data.get('sku')})\n"
            f"**Actor ID:** {data.get('deleted_by')}"
        )
        return {"content": message}
    if event == "SYSTEM_ALERT":
        message = data.get("message", "")
        return {"content": f"**[NEXCORE SYSTEM ALERT]**\n```\n{message}\n```"}
    return None


def process_notification(ch: BlockingChannel, method: Basic.Deliver, properties: BasicProperties, body: bytes) -> None:
    """Consumes events from 'nexcore_notifications' and posts them to Discord."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        logger.error("Failed to decode notification payload; discarding message.")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        return

    payload = _build_discord_payload(data)
    if payload is None:
        logger.warning("Ignoring unknown notification event: %s", data.get("event"))
        ch.basic_ack(delivery_tag=method.delivery_tag)
        return

    if not settings.DISCORD_WEBHOOK_URL:
        logger.warning("DISCORD_WEBHOOK_URL is not configured; dropping notification.")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        return

    try:
        response = requests.post(settings.DISCORD_WEBHOOK_URL, json=payload, timeout=5)
        response.raise_for_status()
        ch.basic_ack(delivery_tag=method.delivery_tag)
        logger.info("Discord notification sent (event=%s).", data.get("event"))
    except requests.RequestException as exc:
        logger.error("Failed to reach Discord API: %s", exc)
        time.sleep(2)
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)


def process_task(ch: BlockingChannel, method: Basic.Deliver, properties: BasicProperties, body: bytes) -> None:
    """Consumes asynchronous maintenance tasks such as orphan asset cleanup."""
    try:
        message = json.loads(body)
    except json.JSONDecodeError:
        logger.error("Failed to decode task payload; discarding message.")
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
        return

    try:
        if message.get("action") == "delete_image":
            raw_url = message.get("data", {}).get("file_path", "")

            if STORAGE_TYPE == "s3":
                if not AWS_S3_BUCKET:
                    raise ValueError("AWS_S3_BUCKET is not configured.")
                domain_prefix = f"https://{AWS_S3_BUCKET}.s3.{AWS_REGION}.amazonaws.com/"
                s3_key = raw_url.replace(domain_prefix, "")
                _get_s3_client().delete_object(Bucket=AWS_S3_BUCKET, Key=s3_key)
                logger.info("Deleted orphaned S3 object: %s", s3_key)
            else:
                physical_path = raw_url.replace("/static/", "/app/uploads/")
                if physical_path and os.path.exists(physical_path):
                    os.remove(physical_path)
                    logger.info("Deleted orphaned local file: %s", physical_path)
                else:
                    logger.warning("Local file not found or invalid path: %s", physical_path)

        ch.basic_ack(delivery_tag=method.delivery_tag)
    except (BotoCoreError, ClientError, OSError, ValueError) as exc:
        logger.error("Task processing error: %s", exc)
        time.sleep(2)
        ch.basic_nack(delivery_tag=method.delivery_tag, requeue=True)


def start_worker() -> None:
    """Connects to RabbitMQ with reconnect backoff and consumes background queues."""
    while True:
        try:
            connection = pika.BlockingConnection(pika.URLParameters(settings.RABBITMQ_URL))
            channel = connection.channel()
            channel.basic_qos(prefetch_count=1)

            channel.queue_declare(queue='nexcore_notifications', durable=True)
            channel.basic_consume(queue='nexcore_notifications', on_message_callback=process_notification)

            channel.queue_declare(queue='nexcore_tasks', durable=True)
            channel.basic_consume(queue='nexcore_tasks', on_message_callback=process_task)

            logger.info("Background worker is active; listening to queues.")
            channel.start_consuming()

        except AMQPConnectionError as exc:
            logger.warning("RabbitMQ unreachable (%s); retrying in 5 seconds.", exc)
            time.sleep(5)
        except Exception:
            logger.exception("Unexpected worker error; restarting loop in 5 seconds.")
            time.sleep(5)

if __name__ == '__main__':
    start_worker()
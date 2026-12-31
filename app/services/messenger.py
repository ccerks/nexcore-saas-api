import logging
import pika
import json
from app.core.config import settings

logger = logging.getLogger(__name__)


class MessengerService:
    @staticmethod
    def publish(queue: str, message: dict) -> None:
        """Publishes a persistent JSON message to the specified durable RabbitMQ queue."""
        if not settings.RABBITMQ_URL:
            logger.warning("RABBITMQ_URL is not configured; skipping publish to queue '%s'.", queue)
            return

        try:
            params = pika.URLParameters(settings.RABBITMQ_URL)
            params.socket_timeout = 5
            connection = pika.BlockingConnection(params)
            channel = connection.channel()
            channel.queue_declare(queue=queue, durable=True)
            channel.basic_publish(
                exchange='',
                routing_key=queue,
                body=json.dumps(message),
                properties=pika.BasicProperties(delivery_mode=2)
            )
            connection.close()
        except Exception:
            logger.exception("Failed to publish message to RabbitMQ queue '%s'.", queue)

    @staticmethod
    def send_notification(message: dict) -> None:
        """Publishes a notification event to 'nexcore_notifications'."""
        MessengerService.publish('nexcore_notifications', message)
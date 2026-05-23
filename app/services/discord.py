from app.services.messenger import MessengerService

class DiscordService:
    
    @staticmethod
    def send_alert(message: str) -> None:
        """
        Transmits critical system alerts to the RabbitMQ queue.
        The external Discord HTTP request is offloaded to the Background Worker
        to prevent blocking the main API execution thread.
        """
        MessengerService.send_notification({
            "event": "SYSTEM_ALERT",
            "message": message
        })
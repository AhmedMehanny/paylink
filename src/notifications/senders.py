import logging
import os

from src.notifications.models import Notification, NotificationChannel

logger = logging.getLogger(__name__)


class MockNotificationSender:
    """Local provider stand-in; it never contacts an external service."""

    def __init__(self, channel: NotificationChannel, fail: bool = False):
        self.channel = channel
        self.fail = fail

    def send(self, notification: Notification) -> None:
        if self.fail:
            raise RuntimeError(f"Mock {self.channel.value} provider is unavailable")

        logger.info(
            "Mock %s delivered notification %s for customer %s: %s",
            self.channel.value,
            notification.id,
            notification.customer_id,
            notification.message,
        )


def build_mock_senders() -> dict[NotificationChannel, MockNotificationSender]:
    failed_channels = {
        name.strip().lower()
        for name in os.getenv("NOTIFICATION_MOCK_FAIL_CHANNELS", "").split(",")
        if name.strip()
    }
    return {
        channel: MockNotificationSender(
            channel,
            fail=channel.value in failed_channels,
        )
        for channel in NotificationChannel
    }

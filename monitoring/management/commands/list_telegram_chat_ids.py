import telebot
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "List Telegram chats that have recently messaged the configured bot."

    def handle(self, *args, **options):
        token = getattr(settings, "TELEGRAM_BOT_TOKEN", "")
        if not token:
            raise CommandError("Set TELEGRAM_BOT_TOKEN before querying Telegram.")
        try:
            updates = telebot.TeleBot(token).get_updates(timeout=0, long_polling_timeout=0)
        except Exception:
            raise CommandError("Telegram getUpdates failed; check the bot token, network, and webhook state.") from None

        chats = {}
        for update in updates:
            message = update.message or update.edited_message or update.channel_post
            if message is None or message.chat is None:
                continue
            sender = message.from_user
            label = (f"@{sender.username}" if sender and sender.username else
                     sender.first_name if sender else message.chat.title or "Telegram chat")
            chats[message.chat.id] = (label, message.chat.type)

        if not chats:
            self.stdout.write("No Telegram chats found. Ask each operator to message the bot, then run this again.")
            return
        for chat_id, (label, chat_type) in sorted(chats.items(), key=lambda item: str(item[0])):
            self.stdout.write(f"{label} ({chat_type}): {chat_id}")

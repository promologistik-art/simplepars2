#!/usr/bin/env python3
"""
Бот для поиска Telegram каналов через Яндекс.
Работает через Bot API, не требует авторизации.
"""

import os
import re
import logging
import requests
from datetime import datetime
from urllib.parse import quote
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

load_dotenv()

# ========== КОНФИГУРАЦИЯ ==========
BOT_TOKEN = os.getenv('BOT_TOKEN')
ADMIN_USERNAME = os.getenv('ADMIN_USERNAME', 'silverzen')

# Файл для сохранения каналов
CHANNELS_FILE = "channels.txt"

# Настройки поиска (только Яндекс)
SEARCH_ENGINE = {
    'name': 'Yandex',
    'url': 'https://yandex.ru/search/?text=site:t.me+{}&lr=213',
    'headers': {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
        'Accept-Language': 'ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3',
    }
}

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ChannelSearcher:
    """Класс для поиска каналов через Яндекс"""
    
    def __init__(self):
        self.channels = set()
        self.load_channels()
    
    def load_channels(self):
        """Загружает сохраненные каналы"""
        if os.path.exists(CHANNELS_FILE):
            try:
                with open(CHANNELS_FILE, 'r', encoding='utf-8') as f:
                    for line in f:
                        username = line.strip()
                        if username:
                            self.channels.add(username)
                logger.info(f"Загружено {len(self.channels)} каналов")
            except Exception as e:
                logger.error(f"Ошибка загрузки: {e}")
    
    def save_channels(self):
        """Сохраняет каналы в файл"""
        try:
            with open(CHANNELS_FILE, 'w', encoding='utf-8') as f:
                for username in sorted(self.channels):
                    f.write(f"{username}\n")
            logger.info(f"Сохранено {len(self.channels)} каналов")
        except Exception as e:
            logger.error(f"Ошибка сохранения: {e}")
    
    def extract_username(self, url_or_text: str) -> str:
        """Извлекает username из ссылки или текста"""
        # Ищем t.me/username
        match = re.search(r't\.me/([a-zA-Z0-9_]+)', url_or_text)
        if match:
            username = match.group(1)
            # Пропускаем служебные
            if username not in ['s', 'joinchat', 'share', 'login', 'auth', 'search']:
                return username
        return None
    
    def search_yandex(self, keyword: str, max_pages: int = 2) -> list:
        """Поиск через Яндекс с пагинацией"""
        results = []
        
        for page in range(max_pages):
            try:
                # Формируем URL с пагинацией
                if page == 0:
                    url = SEARCH_ENGINE['url'].format(quote(keyword))
                else:
                    url = SEARCH_ENGINE['url'].format(quote(keyword)) + f"&p={page}"
                
                headers = SEARCH_ENGINE['headers']
                
                logger.info(f"Запрос к Яндексу: {url}")
                response = requests.get(url, headers=headers, timeout=15)
                
                if response.status_code != 200:
                    logger.warning(f"Яндекс вернул код {response.status_code}")
                    continue
                
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # Ищем все ссылки
                for link in soup.find_all('a', href=True):
                    href = link['href']
                    
                    # Прямая ссылка на t.me
                    if 't.me/' in href and not href.startswith('/'):
                        username = self.extract_username(href)
                        if username and username not in results:
                            results.append(username)
                            logger.info(f"  Найден: @{username}")
                    
                    # Ссылка через редирект Яндекса
                    elif 'yandex.ru/redir' in href or 'yandex.ru/click' in href:
                        # Извлекаем реальную ссылку
                        match = re.search(r'url=(https?://[^&]+)', href)
                        if match:
                            real_url = match.group(1)
                            username = self.extract_username(real_url)
                            if username and username not in results:
                                results.append(username)
                                logger.info(f"  Найден: @{username}")
                
                # Небольшая задержка между страницами
                if page < max_pages - 1:
                    import time
                    time.sleep(1)
                    
            except Exception as e:
                logger.error(f"Ошибка поиска в Яндексе (страница {page}): {e}")
        
        return results
    
    def search_by_keyword(self, keyword: str, callback=None) -> dict:
        """Поиск по одному ключевому слову"""
        results = {
            'keyword': keyword,
            'found': [],
            'total': 0,
            'new': 0
        }
        
        if callback:
            # Используем await-safe вызов
            import asyncio
            asyncio.create_task(callback(f"🔍 Ищу: {keyword}"))
        
        # Поиск в Яндексе
        if callback:
            asyncio.create_task(callback(f"   📊 Яндекс..."))
        
        yandex_results = self.search_yandex(keyword)
        results['found'] = yandex_results
        results['total'] = len(yandex_results)
        
        # Добавляем новые
        for username in yandex_results:
            if username not in self.channels:
                self.channels.add(username)
                results['new'] += 1
                if callback:
                    asyncio.create_task(callback(f"   ✅ + @{username}"))
        
        return results
    
    def search_by_keywords(self, keywords: list, callback=None) -> dict:
        """Поиск по списку ключевых слов"""
        stats = {
            'keywords': len(keywords),
            'total_found': 0,
            'total_new': 0,
            'by_keyword': {}
        }
        
        for keyword in keywords:
            result = self.search_by_keyword(keyword, callback)
            stats['total_found'] += result['total']
            stats['total_new'] += result['new']
            stats['by_keyword'][keyword] = result
        
        # Сохраняем после каждого поиска
        self.save_channels()
        
        return stats
    
    def get_channels_list(self) -> list:
        """Возвращает список каналов"""
        return sorted(self.channels)
    
    def clear(self):
        """Очищает список каналов"""
        self.channels.clear()
        self.save_channels()


# Инициализация
searcher = ChannelSearcher()


async def check_admin(update: Update) -> bool:
    """Проверка прав администратора"""
    user = update.effective_user
    username = user.username if user.username else ''
    
    if username != ADMIN_USERNAME:
        await update.message.reply_text("❌ Доступ запрещен")
        return False
    return True


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик /start"""
    if not await check_admin(update):
        return
    
    keyboard = [
        [InlineKeyboardButton("🔍 Поиск каналов", callback_data="search")],
        [InlineKeyboardButton("📋 Показать каналы", callback_data="show")],
        [InlineKeyboardButton("📤 Экспорт", callback_data="export")],
        [InlineKeyboardButton("🗑 Очистить", callback_data="clear")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        f"🤖 *Бот для поиска Telegram каналов*\n\n"
        f"Я ищу каналы через поисковую систему Яндекс.\n\n"
        f"📊 *В базе:* {len(searcher.get_channels_list())} каналов\n\n"
        f"*Как использовать:*\n"
        f"1. Нажми 'Поиск'\n"
        f"2. Введи ключевые слова через запятую\n"
        f"3. Бот найдет каналы\n\n"
        f"*Пример:* `озон, wildberries, маркетплейс`",
        reply_markup=reply_markup,
        parse_mode='Markdown'
    )


async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик кнопок"""
    query = update.callback_query
    await query.answer()
    
    if not await check_admin(update):
        await query.edit_message_text("❌ Доступ запрещен")
        return
    
    if query.data == "search":
        await query.edit_message_text(
            "📝 *Введите ключевые слова*\n\n"
            "Через запятую:\n"
            "`озон, wildberries, маркетплейс, закуп в китае`\n\n"
            "Или каждое с новой строки.",
            parse_mode='Markdown'
        )
        context.user_data['waiting_for_keywords'] = True
    
    elif query.data == "show":
        await show_channels(update, context)
    
    elif query.data == "export":
        await export_channels(update, context)
    
    elif query.data == "clear":
        searcher.clear()
        await query.edit_message_text("✅ База каналов очищена!")


async def show_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Показать список каналов"""
    channels = searcher.get_channels_list()
    
    if not channels:
        await update.callback_query.edit_message_text("📭 База пуста. Нажмите 'Поиск' чтобы начать.")
        return
    
    message = f"📋 *Найденные каналы:* ({len(channels)})\n\n"
    
    for i, username in enumerate(channels[:50], 1):
        message += f"{i}. [{username}](https://t.me/{username})\n"
    
    if len(channels) > 50:
        message += f"\n... и еще {len(channels) - 50} каналов"
    
    await update.callback_query.edit_message_text(
        message,
        parse_mode='Markdown',
        disable_web_page_preview=True
    )


async def export_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Экспорт каналов"""
    channels = searcher.get_channels_list()
    
    if not channels:
        await update.callback_query.edit_message_text("📭 Нет каналов для экспорта!")
        return
    
    # Формируем список для комментатора
    commenter_list = [f"@{ch}" for ch in channels]
    
    # Сохраняем в файл
    with open('channels_for_commenter.txt', 'w', encoding='utf-8') as f:
        f.write('\n'.join(commenter_list))
    
    # Показываем первые 20
    preview = '\n'.join(commenter_list[:20])
    
    await update.callback_query.edit_message_text(
        f"✅ *Экспорт завершен!*\n\n"
        f"📊 Всего: {len(channels)} каналов\n"
        f"📁 Файл: `channels_for_commenter.txt`\n\n"
        f"📄 *Первые 20 каналов:*\n"
        f"`{preview}`",
        parse_mode='Markdown'
    )


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработка текстовых сообщений (ключевых слов)"""
    if not await check_admin(update):
        return
    
    if not context.user_data.get('waiting_for_keywords'):
        return
    
    context.user_data['waiting_for_keywords'] = False
    text = update.message.text
    
    # Парсим ключевые слова
    keywords = []
    if ',' in text:
        keywords = [k.strip() for k in text.split(',')]
    else:
        keywords = [k.strip() for k in text.split('\n') if k.strip()]
    
    keywords = [k for k in keywords if k]
    
    if not keywords:
        await update.message.reply_text("❌ Не найдено ключевых слов")
        return
    
    await update.message.reply_text(
        f"🔍 *Начинаю поиск*\n\n"
        f"📋 Ключевых слов: {len(keywords)}\n"
        f"⏳ Это может занять 1-2 минуты...",
        parse_mode='Markdown'
    )
    
    async def send_status(msg):
        await update.message.reply_text(msg)
    
    stats = searcher.search_by_keywords(keywords, send_status)
    
    # Формируем результат
    result_text = (
        f"🎉 *Поиск завершен!*\n\n"
        f"📊 *Результаты:*\n"
        f"• Всего найдено: {stats['total_found']}\n"
        f"• Добавлено новых: {stats['total_new']}\n"
        f"• Всего в базе: {len(searcher.get_channels_list())}\n\n"
        f"🔑 *По ключевым словам:*\n"
    )
    
    for kw, data in stats['by_keyword'].items():
        if data['total'] > 0:
            result_text += f"  • {kw}: {data['total']} каналов\n"
        else:
            result_text += f"  • {kw}: ничего не найдено\n"
    
    result_text += f"\nИспользуйте /start для продолжения."
    
    await update.message.reply_text(result_text, parse_mode='Markdown')


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /stats"""
    if not await check_admin(update):
        return
    
    channels = searcher.get_channels_list()
    
    await update.message.reply_text(
        f"📊 *Статистика*\n\n"
        f"📝 Каналов в базе: {len(channels)}\n"
        f"📁 Файл: {CHANNELS_FILE}\n"
        f"🔍 Поисковик: Яндекс",
        parse_mode='Markdown'
    )


def main():
    """Запуск бота"""
    logger.info("🚀 Запуск бота...")
    
    app = Application.builder().token(BOT_TOKEN).build()
    
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("stats", stats_command))
    app.add_handler(CallbackQueryHandler(button_callback))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    
    logger.info("✅ Бот готов!")
    app.run_polling()


if __name__ == "__main__":
    main()
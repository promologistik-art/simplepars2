#!/usr/bin/env python3
"""
Бот для поиска Telegram каналов через поисковые системы.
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

# Настройки поиска
SEARCH_ENGINES = [
    {
        'name': 'Google',
        'url': 'https://www.google.com/search?q=site:t.me+{}&num=50',
        'headers': {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    },
    {
        'name': 'DuckDuckGo',
        'url': 'https://html.duckduckgo.com/html/?q=site:t.me+{}',
        'headers': {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    }
]

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class ChannelSearcher:
    """Класс для поиска каналов через поисковики"""
    
    def __init__(self):
        self.channels = set()  # используем set для уникальности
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
            if username not in ['s', 'joinchat', 'share', 'login', 'auth']:
                return username
        return None
    
    def search_google(self, keyword: str) -> list:
        """Поиск через Google"""
        results = []
        try:
            url = SEARCH_ENGINES[0]['url'].format(quote(keyword))
            headers = SEARCH_ENGINES[0]['headers']
            
            response = requests.get(url, headers=headers, timeout=15)
            
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # Ищем ссылки в результатах Google
                for link in soup.find_all('a', href=True):
                    href = link['href']
                    # Google оборачивает ссылки в /url?q=
                    if '/url?q=' in href:
                        match = re.search(r'/url\?q=(https?://[^&]+)', href)
                        if match:
                            url = match.group(1)
                            username = self.extract_username(url)
                            if username and username not in results:
                                results.append(username)
                    else:
                        username = self.extract_username(href)
                        if username and username not in results:
                            results.append(username)
                            
        except Exception as e:
            logger.error(f"Ошибка поиска в Google: {e}")
        
        return results
    
    def search_duckduckgo(self, keyword: str) -> list:
        """Поиск через DuckDuckGo"""
        results = []
        try:
            url = SEARCH_ENGINES[1]['url'].format(quote(keyword))
            headers = SEARCH_ENGINES[1]['headers']
            
            response = requests.get(url, headers=headers, timeout=15)
            
            if response.status_code == 200:
                soup = BeautifulSoup(response.text, 'html.parser')
                
                for link in soup.find_all('a', href=True):
                    href = link['href']
                    username = self.extract_username(href)
                    if username and username not in results:
                        results.append(username)
                        
        except Exception as e:
            logger.error(f"Ошибка поиска в DuckDuckGo: {e}")
        
        return results
    
    def search_by_keyword(self, keyword: str, callback=None) -> dict:
        """Поиск по одному ключевому слову"""
        results = {
            'keyword': keyword,
            'google': [],
            'duckduckgo': [],
            'total': 0,
            'new': 0
        }
        
        if callback:
            callback(f"🔍 Ищу: {keyword}")
        
        # Поиск в Google
        if callback:
            callback(f"   📊 Google...")
        google_results = self.search_google(keyword)
        results['google'] = google_results
        
        # Поиск в DuckDuckGo
        if callback:
            callback(f"   📊 DuckDuckGo...")
        ddg_results = self.search_duckduckgo(keyword)
        results['duckduckgo'] = ddg_results
        
        # Объединяем результаты
        all_found = set(google_results + ddg_results)
        results['total'] = len(all_found)
        
        # Добавляем новые
        for username in all_found:
            if username not in self.channels:
                self.channels.add(username)
                results['new'] += 1
                if callback:
                    callback(f"   ✅ + @{username}")
        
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
        f"Я ищу каналы через поисковые системы:\n"
        f"• Google\n"
        f"• DuckDuckGo\n\n"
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
    
    await update.message.reply_text(
        f"🎉 *Поиск завершен!*\n\n"
        f"📊 *Результаты:*\n"
        f"• Всего найдено: {stats['total_found']}\n"
        f"• Добавлено новых: {stats['total_new']}\n"
        f"• Всего в базе: {len(searcher.get_channels_list())}\n\n"
        f"🔑 *По ключевым словам:*\n" +
        "\n".join([f"  • {kw}: {data['total']} каналов" for kw, data in stats['by_keyword'].items()]) +
        f"\n\nИспользуйте /start для продолжения.",
        parse_mode='Markdown'
    )


async def stats_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Команда /stats"""
    if not await check_admin(update):
        return
    
    channels = searcher.get_channels_list()
    
    await update.message.reply_text(
        f"📊 *Статистика*\n\n"
        f"📝 Каналов в базе: {len(channels)}\n"
        f"📁 Файл: {CHANNELS_FILE}",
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
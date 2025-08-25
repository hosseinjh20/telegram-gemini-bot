# main.py - نسخه نهایی با قابلیت خواندن متن، عکس، فایل متنی و PDF
import os
import google.generativeai as genai
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
import io
from PIL import Image
import fitz  # PyMuPDF

# --- بخش مهم: خواندن توکن‌ها از بخش Secrets ---
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")

# --- بخش پیکربندی مدل Gemini ---
try:
    genai.configure(api_key=GEMINI_API_KEY)
    model = genai.GenerativeModel('gemini-1.5-flash-latest')
    print("Gemini AI Model configured successfully.")
except Exception as e:
    print(f"Error configuring Gemini: {e}")
    exit()

# --- توابع ربات تلگرام ---

# تابع برای دستور /start
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_name = update.effective_user.first_name
    await update.message.reply_text(
        f"سلام {user_name}!\n"
        "من می‌توانم به پیام‌های متنی، فایل‌های متنی، PDF و عکس‌های شما پاسخ دهم."
    )

# تابع برای پردازش پیام‌های متنی
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_message = update.message.text
    processing_message = await update.message.reply_text("🧠 در حال پردازش متن...")

    try:
        # برای حفظ تاریخچه مکالمه، از chat session استفاده می‌کنیم
        chat = model.start_chat(history=[])
        response = chat.send_message(user_message)
        
        await context.bot.edit_message_text(text=response.text, chat_id=update.effective_chat.id, message_id=processing_message.message_id)
    except Exception as e:
        print(f"An error occurred in handle_message: {e}")
        await context.bot.edit_message_text(text="متاسفانه در پردازش متن شما خطایی رخ داد.", chat_id=update.effective_chat.id, message_id=processing_message.message_id)


# تابع برای پردازش فایل‌ها (داکیومنت‌ها)
async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    processing_message = await update.message.reply_text("📄 در حال خواندن فایل...")
    try:
        document = update.message.document
        file = await document.get_file()
        file_content_bytes = await file.download_as_bytearray()
        
        file_text = ""
        
        # بررسی نوع فایل
        if document.mime_type == 'application/pdf':
            # پردازش فایل PDF
            try:
                pdf_document = fitz.open(stream=file_content_bytes, filetype="pdf")
                for page in pdf_document:
                    file_text += page.get_text()
                pdf_document.close()
                if not file_text.strip(): # اگر متنی استخراج نشد (مثلا PDF اسکن شده بود)
                    file_text = "متن قابل استخراجی از این فایل PDF یافت نشد. ممکن است فایل اسکن شده باشد."
            except Exception as pdf_error:
                print(f"PDF processing error: {pdf_error}")
                file_text = "در پردازش فایل PDF خطایی رخ داد."

        else:
            # پردازش فایل‌های متنی دیگر
            try:
                file_text = file_content_bytes.decode('utf-8')
            except UnicodeDecodeError:
                await context.bot.edit_message_text(text="این فرمت فایل پشتیبانی نمی‌شود. لطفاً فایل‌های متنی یا PDF ارسال کنید.", chat_id=update.effective_chat.id, message_id=processing_message.message_id)
                return

        caption = update.message.caption or "این فایل را خلاصه کن یا توضیح بده."
        prompt = f"متن زیر محتوای یک فایل است. لطفاً به درخواست کاربر در مورد آن پاسخ بده.\n\nدرخواست کاربر: '{caption}'\n\n--- محتوای فایل ---\n{file_text}"
        
        response = model.generate_content(prompt)
        await context.bot.edit_message_text(text=response.text, chat_id=update.effective_chat.id, message_id=processing_message.message_id)

    except Exception as e:
        print(f"An error occurred in handle_document: {e}")
        await context.bot.edit_message_text(text="متاسفانه در پردازش فایل شما خطایی رخ داد.", chat_id=update.effective_chat.id, message_id=processing_message.message_id)


# تابع برای پردازش عکس‌ها (JPG, PNG, ...)
async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    processing_message = await update.message.reply_text("🖼️ در حال تحلیل تصویر...")
    try:
        # دریافت عکس با بالاترین کیفیت
        photo_file = await update.message.photo[-1].get_file()
        photo_bytes = await photo_file.download_as_bytearray()
        
        img = Image.open(io.BytesIO(photo_bytes))
        
        caption = update.message.caption or "این عکس را توصیف کن."
        
        response = model.generate_content([caption, img])
        
        await context.bot.edit_message_text(text=response.text, chat_id=update.effective_chat.id, message_id=processing_message.message_id)

    except Exception as e:
        print(f"An error occurred in handle_photo: {e}")
        await context.bot.edit_message_text(text="متاسفانه در پردازش عکس شما خطایی رخ داد.", chat_id=update.effective_chat.id, message_id=processing_message.message_id)


# --- بخشی برای ۲۴ ساعته فعال نگه داشتن ربات ---
class KeepAliveHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"Bot is running.")

def run_keep_alive_server():
    server = HTTPServer(('0.0.0.0', 8080), KeepAliveHandler)
    server.serve_forever()

# --- تابع اصلی برای شروع به کار ربات ---
def main() -> None:
    if not TELEGRAM_TOKEN or not GEMINI_API_KEY:
        print("Error: TELEGRAM_TOKEN or GEMINI_API_KEY not found in Secrets.")
        return
        
    application = Application.builder().token(TELEGRAM_TOKEN).build()
    
    # افزودن دستورات و پردازشگرها
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    application.add_handler(MessageHandler(filters.Document.ALL, handle_document)) # پردازشگر همه فایل‌ها
    application.add_handler(MessageHandler(filters.PHOTO, handle_photo)) # پردازشگر عکس
    
    print("Bot is starting with PDF and photo support...")
    application.run_polling()

if __name__ == '__main__':
    keep_alive_thread = threading.Thread(target=run_keep_alive_server)
    keep_alive_thread.daemon = True
    keep_alive_thread.start()
    main()
    
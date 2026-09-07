import asyncio
import logging
import sqlite3
import re
from bs4 import BeautifulSoup
from curl_cffi import requests
from telegram import Bot, InputMediaPhoto

# ================= CONFIGURATION =================
# Укажите ваш токен бота и ID чата / канала
TELEGRAM_BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
TELEGRAM_CHAT_ID = "YOUR_TELEGRAM_CHAT_ID" 

CHECK_INTERVAL = 300  # Интервал проверки — 5 минут

# Ссылки для ПРОДАЖИ (квартиры, дома, участки от частников)
URLS_TO_PARSE = [
    # --- OLX: Одесса ---
    "https://www.olx.ua/d/uk/nedvizhimost/kvartiry/prodazha-kvartir/odessa/?search%5Bprivate_business%5D=private",
    "https://www.olx.ua/d/uk/nedvizhimost/doma/prodazha-domov/odessa/?search%5Bprivate_business%5D=private",
    "https://www.olx.ua/d/uk/nedvizhimost/zemlya/prodazha-zemli/odessa/?search%5Bprivate_business%5D=private",
    
    # --- OLX: Черноморск ---
    "https://www.olx.ua/d/uk/nedvizhimost/kvartiry/prodazha-kvartir/chernomorsk/?search%5Bprivate_business%5D=private",
    "https://www.olx.ua/d/uk/nedvizhimost/doma/prodazha-domov/chernomorsk/?search%5Bprivate_business%5D=private",
    "https://www.olx.ua/d/uk/nedvizhimost/zemlya/prodazha-zemli/chernomorsk/?search%5Bprivate_business%5D=private",
    
    # --- OLX: Великодолинское ---
    "https://www.olx.ua/d/uk/nedvizhimost/kvartiry/prodazha-kvartir/velikodolinskoe/?search%5Bprivate_business%5D=private",
    "https://www.olx.ua/d/uk/nedvizhimost/doma/prodazha-domov/velikodolinskoe/?search%5Bprivate_business%5D=private",
    "https://www.olx.ua/d/uk/nedvizhimost/zemlya/prodazha-zemli/velikodolinskoe/?search%5Bprivate_business%5D=private",

    # --- DOM.RIA: Одесса ---
    "https://dom.ria.com/uk/prodazha-kvartir/odessa/?user_type=1",
    "https://dom.ria.com/uk/prodazha-domov/odessa/?user_type=1",
    "https://dom.ria.com/uk/prodazha-zemli/odessa/?user_type=1",
    
    # --- DOM.RIA: Черноморск ---
    "https://dom.ria.com/uk/prodazha-kvartir/illichivsk/?user_type=1",
    "https://dom.ria.com/uk/prodazha-domov/illichivsk/?user_type=1",
    "https://dom.ria.com/uk/prodazha-zemli/illichivsk/?user_type=1",
    
    # --- DOM.RIA: Великодолинское ---
    "https://dom.ria.com/uk/prodazha-kvartir/velikodolinskoe/?user_type=1",
    "https://dom.ria.com/uk/prodazha-domov/velikodolinskoe/?user_type=1",
    "https://dom.ria.com/uk/prodazha-zemli/velikodolinskoe/?user_type=1"
]

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
bot = Bot(token=TELEGRAM_BOT_TOKEN)

# ================= DATABASE =================
def init_db():
    conn = sqlite3.connect("parsed_sale.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sent_ads (
            url TEXT PRIMARY KEY
        )
    """)
    conn.commit()
    conn.close()

def is_ad_sent(url):
    conn = sqlite3.connect("parsed_sale.db")
    cursor = conn.cursor()
    cursor.execute("SELECT 1 FROM sent_ads WHERE url = ?", (url,))
    result = cursor.fetchone()
    conn.close()
    return result is not None

def mark_ad_sent(url):
    conn = sqlite3.connect("parsed_sale.db")
    cursor = conn.cursor()
    cursor.execute("INSERT OR IGNORE INTO sent_ads (url) VALUES (?)", (url,))
    conn.commit()
    conn.close()

# ================= PARSERS =================
def fetch_html(url):
    try:
        response = requests.get(url, impersonate="chrome110", timeout=15)
        if response.status_code == 200:
            return response.text
    except Exception as e:
        logging.error(f"Ошибка запроса {url}: {e}")
    return None

def parse_olx_ad(url):
    html = fetch_html(url)
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")

    title_meta = soup.find("meta", property="og:title")
    if title_meta and title_meta.get("content"):
        title = title_meta["content"].split(" - ")[0].strip()
    else:
        title_elem = soup.find("h1") or soup.find("h4")
        title = title_elem.get_text(strip=True) if title_elem else "Продажа (OLX)"

    price = "Цена не указана"
    price_elem = soup.find("h3", re.compile(r"css-")) or soup.find("div", {"data-testid": "ad-price-container"})
    if price_elem:
        price = price_elem.get_text(strip=True)

    photos = []
    og_image = soup.find("meta", property="og:image")
    if og_image and og_image.get("content"):
        photos.append(og_image["content"])

    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src")
        if src and "olx" in src and ("photos" in src or "images" in src) and not src.endswith(".svg"):
            clean_src = src.split(";")[0]
            if clean_src not in photos:
                photos.append(clean_src)

    return {"title": title, "price": price, "photos": photos[:10], "url": url, "source": "OLX"}

def parse_domria_ad(url):
    html = fetch_html(url)
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")

    title_meta = soup.find("meta", property="og:title")
    title = title_meta["content"] if title_meta and title_meta.get("content") else "Продажа (DOM.RIA)"

    price_elem = soup.find("th", class_="price") or soup.find("b", class_="size22") or soup.find("span", class_="price")
    price = price_elem.get_text(strip=True) if price_elem else "Цена не указана"

    photos = []
    og_image = soup.find("meta", property="og:image")
    if og_image and og_image.get("content"):
        photos.append(og_image["content"])

    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src")
        if src and ("ria.com/photos" in src or "cdn.ria.com" in src) and not src.endswith(".svg"):
            big_src = re.sub(r'(\d+)f\.jpg', r'\1f.jpg', src)
            if big_src not in photos:
                photos.append(big_src)

    return {"title": title, "price": price, "photos": photos[:10], "url": url, "source": "DOM.RIA"}

# ================= TELEGRAM SENDER =================
async def send_to_telegram(ad_data):
    caption = (
        f"🏷️ **ПРОДАЖА ({ad_data['source']}) — Собственник**\n\n"
        f"📌 **{ad_data['title']}**\n"
        f"💰 **Цена:** {ad_data['price']}\n\n"
        f"🔗 [Перейти к объявлению]({ad_data['url']})"
    )

    photos = ad_data.get("photos", [])
    if photos:
        media = []
        for i, photo_url in enumerate(photos):
            if i == 0:
                media.append(InputMediaPhoto(media=photo_url, caption=caption, parse_mode="Markdown"))
            else:
                media.append(InputMediaPhoto(media=photo_url))

        try:
            await bot.send_media_group(chat_id=TELEGRAM_CHAT_ID, media=media)
            return True
        except Exception as e:
            logging.error(f"Ошибка отправки альбома: {e}. Пробуем отправку 1 фото...")

    try:
        if photos:
            await bot.send_photo(chat_id=TELEGRAM_CHAT_ID, photo=photos[0], caption=caption, parse_mode="Markdown")
        else:
            await bot.send_message(chat_id=TELEGRAM_CHAT_ID, text=caption, parse_mode="Markdown")
        return True
    except Exception as e:
        logging.error(f"Ошибка отправки сообщения в Telegram: {e}")
        return False

# ================= MAIN LOOP =================
async def main():
    init_db()
    logging.info("🚀 Парсер ПРОДАЖИ (OLX + DOM.RIA) запущен!")

    while True:
        for target_url in URLS_TO_PARSE:
            logging.info(f"Проверка: {target_url}")
            html = fetch_html(target_url)
            if not html:
                continue

            soup = BeautifulSoup(html, "html.parser")
            links = []

            if "olx.ua" in target_url:
                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    if "/d/uk/obyavlenie/" in href or "/d/obyavlenie/" in href:
                        full_url = "https://www.olx.ua" + href.split("#")[0] if href.startswith("/") else href.split("#")[0]
                        if full_url not in links:
                            links.append(full_url)
            elif "dom.ria.com" in target_url:
                for a in soup.find_all("a", href=True):
                    href = a["href"]
                    if "/ru/" in href or "/uk/" in href:
                        if any(k in href for k in ["-realty-", "-dom-", "-kvartira-", "-zemlya-"]):
                            full_url = "https://dom.ria.com" + href.split("#")[0] if href.startswith("/") else href.split("#")[0]
                            if full_url not in links:
                                links.append(full_url)

            for link in links:
                if not is_ad_sent(link):
                    logging.info(f"Найдено новое объявление: {link}")
                    
                    if "olx.ua" in link:
                        ad_data = parse_olx_ad(link)
                    else:
                        ad_data = parse_domria_ad(link)

                    if ad_data:
                        success = await send_to_telegram(ad_data)
                        if success:
                            mark_ad_sent(link)
                            await asyncio.sleep(3)

        logging.info(f"Ожидание {CHECK_INTERVAL} секунд перед следующей проверкой...")
        await asyncio.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    asyncio.run(main())
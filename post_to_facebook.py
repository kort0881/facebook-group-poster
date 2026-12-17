#!/usr/bin/env python3
"""
Facebook Group Poster v4 — Playwright (новый headless, Facebook не видит).
Публикует текст + файл через настоящий браузер.
"""
import os
import sys
import json
import base64
import time
import random
import re
from datetime import datetime

from key_loader import (
    load_premium_keys,
    load_fallback_keys,
    load_light_verified_keys,
    create_public_file,
)


def load_keys():
    all_keys = []
    key_stats = None
    source_info = ""
    if os.path.exists(PREMIUM_FOLDER):
        log("📁 Ищем ключи в results/premium/...")
        all_keys, key_stats = load_premium_keys()
        if all_keys:
            source_info = "results/premium (elite + premium + good)"
            log(f"✅ Загружено из results/premium: {len(all_keys)} ключей")
    if not all_keys:
        log("📁 Premium пусто, ищем verified/semi_dead...")
        all_keys, filename, source = load_fallback_keys()
        if all_keys:
            source_info = f"{source} ({filename})"
            log(f"✅ Fallback: {len(all_keys)} ключей из {filename}")
        else:
            log("⚠️ verified/semi_dead нет, пробуем checked/latest/verified.txt...")
            all_keys = load_light_verified_keys()
            if all_keys:
                source_info = "checked/latest/verified.txt (TCP-only)"
                log(f"✅ Fallback: {len(all_keys)} ключей из checked/latest/verified.txt")
    return all_keys, key_stats, source_info


# --- КОНФИГУРАЦИЯ ---
DRY_RUN = os.environ.get("FB_DRY_RUN", "0") == "1"
COOKIES_B64 = os.environ.get("FACEBOOK_COOKIES_B64", "")
FB_GROUP_ID = os.environ.get("FB_GROUP_ID", "2478873955927710")
# Постинг на Страницу через Graph API (Page-токен). Если заданы оба — приоритет у Страницы.
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "")
FB_PAGE_TOKEN = os.environ.get("FB_PAGE_TOKEN", "")
FB_KEYS_URL = os.environ.get("FB_KEYS_URL", "")
VK_TOKEN = os.environ.get("VK_TOKEN", "")
VK_OWNER_ID = os.environ.get("VK_OWNER_ID", "")

WORK_DIR = os.path.dirname(os.path.abspath(__file__))
RESULTS_FOLDER = os.path.join(WORK_DIR, "results")
PREMIUM_FOLDER = os.path.join(RESULTS_FOLDER, "premium")
COVER_PUBLIC = os.path.join(WORK_DIR, "cover_public.jpg")


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


def build_post_text(total_keys, public_count):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    return (
        f"🔥 Проверенные прокси-ключи\n"
        f"📅 {now}\n"
        f"📦 В файле: {public_count}\n"
        f"📊 Всего ключей: {total_keys}\n"
        f"📡 VLESS | VMess | Trojan | SS\n\n"
        f"#vpn #proxy #vless #vmess #trojan #shadowsocks #бесплатно"
    )


async def _try_selectors(page, selectors, what, timeout=5000):
    """Перебирает селекторы и возвращает первый видимый локатор или None."""
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            await loc.wait_for(state="visible", timeout=timeout)
            log(f"✅ Найден {what}: {sel}")
            return loc
        except Exception:
            continue
    return None


async def post_with_playwright(post_text: str, file_path: str | None = None) -> bool:
    """Публикация через Playwright (Facebook не детектит)."""
    from playwright.async_api import async_playwright

    cookies = []
    if COOKIES_B64:
        try:
            cookies = json.loads(base64.b64decode(COOKIES_B64).decode("utf-8"))
            log(f"✅ Загружено {len(cookies)} кук")
        except Exception as e:
            log(f"❌ Ошибка загрузки кук: {e}")
            return False
    else:
        log("❌ FACEBOOK_COOKIES_B64 пуста")
        return False

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
            ],
        )
        context = await browser.new_context(
            viewport={"width": 1920, "height": 1080},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/127.0.0.0 Safari/537.36"
            ),
            locale="ru-RU",
            timezone_id="Europe/Moscow",
        )

        # Ставим куки
        added = 0
        for c in cookies:
            try:
                cookie = {
                    "name": c.get("name", ""),
                    "value": c.get("value", ""),
                    "domain": c.get("domain", ".facebook.com"),
                    "path": c.get("path", "/"),
                }
                if c.get("secure", True):
                    cookie["secure"] = True
                if c.get("httpOnly"):
                    cookie["httpOnly"] = True
                if "expiry" in c:
                    cookie["expires"] = c["expiry"]
                elif "expirationDate" in c:
                    cookie["expires"] = int(c["expirationDate"])
                elif c.get("expires", -1) and c.get("expires", -1) > 0:
                    cookie["expires"] = float(c["expires"])

                if "facebook" not in cookie["domain"] and "fbcdn" not in cookie["domain"]:
                    continue
                await context.add_cookies([cookie])
                added += 1
            except Exception:
                pass
        log(f"✅ Установлено кук: {added}/{len(cookies)}")

        page = await context.new_page()

        try:
            url = f"https://www.facebook.com/groups/{FB_GROUP_ID}/"
            log(f"🌐 Открываем: {url}")
            await page.goto(url, wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(3000)

            # Проверка: не редиректнуло ли на логин
            if "login" in page.url or await page.locator('input[name="email"]').count() > 0:
                log(f"❌ Куки невалидны — редирект на логин ({page.url})")
                await page.screenshot(path="fb_error_login.png")
                with open("fb_error_login.html", "w", encoding="utf-8") as f:
                    f.write(await page.content())
                return False

            log(f"📍 Текущий URL: {page.url}")

            # --- Поиск кнопки создания поста ---
            log("🔍 Ищем поле ввода...")
            create_selectors = [
                'div[role="button"]:has-text("Напишите что-нибудь")',
                'span:has-text("Напишите что-нибудь")',
                'div[role="button"]:has-text("Написать что-нибудь")',
                'div[role="button"]:has-text("Write something")',
                'span:has-text("Write something")',
                'div[role="button"]:has-text("Create post")',
                'a[href*="composer"]',
            ]
            create_btn = await _try_selectors(page, create_selectors, "кнопка создания поста", timeout=4000)

            if create_btn:
                await create_btn.click()
                await page.wait_for_timeout(2500)
            else:
                log("⚠️ Кнопка не найдена, пробуем открыть композер через диалог...")
                pass

            # --- Поиск редактора ---
            log("✏️ Ищем редактор...")
            editor_selectors = [
                '[role="dialog"] div[contenteditable="true"][role="textbox"]',
                '[role="dialog"] div[contenteditable="true"]',
                'div[contenteditable="true"][role="textbox"]',
                'div[contenteditable="true"][data-lexical-editor="true"]',
                'div[contenteditable="true"]',
            ]
            editor = await _try_selectors(page, editor_selectors, "редактор", timeout=10000)

            if not editor:
                log("❌ Редактор не найден")
                await page.screenshot(path="fb_error_editor.png")
                with open("fb_error_editor.html", "w", encoding="utf-8") as f:
                    f.write(await page.content())
                return False

            await editor.click()
            await page.wait_for_timeout(500)

            # --- Ввод текста (без Enter — чтобы не опубликовать раньше времени) ---
            log("✏️ Вводим текст...")
            await page.keyboard.insert_text(post_text)
            await page.wait_for_timeout(1000)
            log("✅ Текст введён")

            # --- Прикрепляем файл ---
            if file_path and os.path.exists(file_path):
                log(f"📎 Прикрепляем файл: {file_path}")
                try:
                    attached = False

                    # 1) Явный документный input (не пикер фото/видео)
                    doc_input = page.locator(
                        'input[type="file"][accept*=".txt"], input[type="file"][accept*="text/plain"]'
                    )
                    if await doc_input.count() > 0:
                        await doc_input.last.set_input_files(file_path)
                        attached = True

                    # 2) Панель вложений композера: Другие параметры -> Файл -> Выбрать файл
                    if not attached:
                        for name in ("Другие параметры публикации", "Дополните публикацию"):
                            btn = page.locator(
                                f'[role="dialog"] [role="button"][aria-label*="{name}"], '
                                f'[role="dialog"] [role="button"]:has-text("{name}")'
                            )
                            try:
                                if await btn.count() > 0:
                                    await btn.last.click(timeout=3000)
                                    await page.wait_for_timeout(1200)
                                    break
                            except Exception:
                                continue
                        file_item = page.get_by_text("Файл", exact=True)
                        try:
                            if await file_item.count() > 0:
                                await file_item.last.click(timeout=3000)
                                await page.wait_for_timeout(1500)
                        except Exception:
                            pass
                        choose = page.get_by_role("button", name="Выбрать файл")
                        try:
                            if await choose.count() > 0:
                                async with page.expect_file_chooser(timeout=8000) as fc_info:
                                    await choose.last.click(timeout=3000)
                                chooser = await fc_info.value
                                await chooser.set_files(file_path)
                                attached = True
                        except Exception:
                            pass

                    # 3) Запасной путь: любой input, не заточенный под image/video
                    if not attached:
                        inputs = page.locator('input[type="file"]')
                        n = await inputs.count()
                        for i in range(n - 1, -1, -1):
                            acc = (await inputs.nth(i).get_attribute("accept")) or ""
                            if "image" not in acc and "video" not in acc:
                                await inputs.nth(i).set_input_files(file_path)
                                attached = True
                                break

                    if not attached:
                        raise RuntimeError("документный input[type=file] не найден")
                    log("✅ Файл прикреплён")
                    await page.wait_for_timeout(3000)
                except Exception as e:
                    log(f"⚠️ Ошибка файла: {e}")

            await page.wait_for_timeout(1000)

            # --- Кнопка публикации (только внутри диалога композера) ---
            log("🚀 Ищем кнопку публикации...")
            composer = page.locator('[role="dialog"]:visible:has(div[contenteditable="true"])').last
            publish_btn = composer.get_by_role(
                "button",
                name=re.compile(r"^(Отправить|Опубликовать|Поделиться|Publish|Post)$", re.I),
            ).last

            try:
                await publish_btn.wait_for(state="visible", timeout=10000)
                await publish_btn.click(force=True)
                log("✅ Кнопка публикации нажата")
            except Exception:
                publish_selectors = [
                    '[role="dialog"] div[role="button"]:has-text("Отправить")',
                    '[role="dialog"] div[role="button"]:has-text("Опубликовать")',
                    '[role="dialog"] div[role="button"]:has-text("Поделиться")',
                    '[role="dialog"] div[role="button"]:has-text("Publish")',
                    '[role="dialog"] div[role="button"]:has-text("Post")',
                    'div[role="button"][aria-label="Опубликовать"]',
                    'div[role="button"][aria-label="Publish"]',
                    'div[role="button"][aria-label="Post"]',
                ]
                publish_btn = None
                for sel in publish_selectors:
                    try:
                        loc = page.locator(sel).last
                        await loc.wait_for(state="visible", timeout=3000)
                        publish_btn = loc
                        log(f"✅ Найдена кнопка: {sel}")
                        break
                    except Exception:
                        continue

                if not publish_btn:
                    log("❌ Кнопка публикации не найдена")
                    await page.screenshot(path="fb_error_publish.png")
                    with open("fb_error_publish.html", "w", encoding="utf-8") as f:
                        f.write(await page.content())
                    return False

                await publish_btn.click(force=True)
                log("✅ Кнопка публикации нажата")

            await page.wait_for_timeout(5000)

            log("✅ Пост опубликован!")
            await page.screenshot(path="fb_success.png")
            return True

        except Exception as e:
            log(f"❌ Ошибка: {e}")
            try:
                await page.screenshot(path="fb_error.png")
                with open("fb_error.html", "w", encoding="utf-8") as f:
                    f.write(await page.content())
            except Exception:
                pass
            return False
        finally:
            await browser.close()


def post_to_page_graph(message: str, link: str = "") -> bool:
    """Публикация на Страницу через Graph API (без браузера и кук)."""
    import urllib.parse
    import urllib.request

    data = {"message": message, "access_token": FB_PAGE_TOKEN}
    if link:
        data["link"] = link
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(
        f"https://graph.facebook.com/v21.0/{FB_PAGE_ID}/feed", data=body, method="POST"
    )
    try:
        resp = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
    except Exception as e:
        detail = ""
        try:
            reader = getattr(e, "read", None)
            if reader:
                detail = reader().decode("utf-8", "replace")
        except Exception:
            pass
        log(f"❌ Graph API ошибка: {e} {detail[:500]}")
        return False
    log(f"✅ Ответ Graph API: {resp[:300]}")
    try:
        ok = "id" in json.loads(resp)
    except Exception:
        ok = False
    return ok


def post_to_vk(message: str) -> bool:
    """Публикация на стену ВК-сообщества (групповой токен)."""
    import urllib.parse
    import urllib.request

    data = {"owner_id": VK_OWNER_ID, "from_group": "1", "message": message, "v": "5.199"}
    if VK_TOKEN.startswith("vk1."):
        data["access_token"] = VK_TOKEN
    else:
        data["access_token"] = VK_TOKEN
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request("https://api.vk.com/method/wall.post", data=body, method="POST")
    try:
        resp = urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "replace")
    except Exception as e:
        log(f"❌ VK ошибка: {e}")
        return False
    log(f"✅ Ответ VK API: {resp[:300]}")
    try:
        j = json.loads(resp)
        return "response" in j and "post_id" in (j["response"] or {})
    except Exception:
        return False


def main():
    log("=" * 70)
    log("📘 FACEBOOK GROUP POSTER v4 (Playwright)")
    log("=" * 70)

    if DRY_RUN:
        log("⚙️ Режим DRY_RUN\n")

    if not COOKIES_B64 and not (FB_PAGE_ID and FB_PAGE_TOKEN):
        log("❌ Ни кук, ни Page-токена (FACEBOOK_COOKIES_B64 / FB_PAGE_ID+FB_PAGE_TOKEN)")
        return 1

    log("\n📥 Загрузка ключей...")
    all_keys, key_stats, source_info = load_keys()
    if not all_keys:
        log("❌ Нет ключей для публикации")
        return 1

    total_keys = len(all_keys)
    log(f"📦 Всего ключей: {total_keys}")
    log(f"📂 Источник: {source_info}")

    log("\n📄 Создание публичного файла...")
    public_file, public_count = create_public_file(all_keys, key_stats)
    log(f"✅ Создан файл: {public_file} ({public_count} ключей)")

    post_text = build_post_text(total_keys, public_count)
    log(f"\n📝 Текст поста:\n{post_text}\n")

    if DRY_RUN:
        log("⚙️ DRY_RUN: пропускаем")
        return 0

    if FB_PAGE_ID and FB_PAGE_TOKEN:
        log(f"\n🚀 Публикация на Страницу {FB_PAGE_ID} через Graph API...")
        msg = post_text
        if FB_KEYS_URL:
            msg = post_text + f"\n\n🔗 Все ключи: {FB_KEYS_URL}"
        ok = post_to_page_graph(msg, FB_KEYS_URL or "")
        if ok:
            log("\n✅ Пост на Странице опубликован")
        else:
            log("\n❌ Не удалось опубликовать на Страницу")
        if VK_TOKEN and VK_OWNER_ID:
            log(f"\n🚀 Публикация в ВК (owner {VK_OWNER_ID})...")
            vk_ok = post_to_vk(msg)
            log("✅ Пост в ВК опубликован" if vk_ok else "❌ Не удалось опубликовать в ВК")
            ok = ok and vk_ok
        return 0 if ok else 1

    log("\n🚀 Публикация через Playwright...")
    import asyncio
    success = asyncio.run(post_with_playwright(post_text, public_file))

    if success:
        log("\n✅ Пост опубликован!")
        return 0
    else:
        log("\n❌ Не удалось опубликовать")
        return 1


if __name__ == "__main__":
    sys.exit(main())

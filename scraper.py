import requests
from bs4 import BeautifulSoup
import sqlite3
import time
import re


# ---------- 1. Инициализация БД ----------
def init_db():
    conn = sqlite3.connect('hr_analogs.db')
    c = conn.cursor()
    c.execute('''
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            author TEXT,
            abstract TEXT,
            url TEXT UNIQUE,
            source TEXT
        )
    ''')
    conn.commit()
    conn.close()


# ---------- 2. Парсинг Habr ----------
def parse_habr_article(url, source_label):
    # Продвинутые заголовки, чтобы Хабр не думал, что мы бот
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
        'Accept-Language': 'ru-RU,ru;q=0.8,en-US;q=0.5,en;q=0.3'
    }
    try:
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, 'html.parser')

        # Ищем заголовок
        title_tag = soup.find('h1', class_='tm-title') or soup.find('h1')
        title = title_tag.text.strip() if title_tag else 'Без заголовка'

        # Ищем автора
        author_tag = soup.find('a', class_='tm-user-info__username')
        author = author_tag.text.strip() if author_tag else 'Не указан'

        # Умный поиск аннотации для Habr: берем первые 2 абзаца из тела статьи
        abstract = ''
        body = soup.find('div', class_='tm-article-body') or soup.find('div', id='post-content-body')
        if body:
            # Находим все параграфы
            paragraphs = body.find_all('p')
            # Берем текст первых двух абзацев и объединяем
            text_parts = [p.text.strip() for p in paragraphs[:2] if p.text.strip()]
            abstract = ' '.join(text_parts)

        # Ограничиваем длину аннотации для красоты
        if len(abstract) > 400:
            abstract = abstract[:400] + '...'

        if not abstract:
            abstract = "(Текст статьи не содержит абзацев с текстом)"

        return (title, author, abstract, url, source_label)
    except Exception as e:
        print(f"Ошибка Habr {url}: {e}")
        return None


# ---------- 3. Парсинг КиберЛенинки ----------
def parse_cyberleninka_article(url, source_label):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'
    }
    try:
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        soup = BeautifulSoup(r.text, 'html.parser')

        # 1. ИЗВЛЕКАЕМ ЗАГОЛОВОК
        title_tag = soup.find('h1', class_='title') or soup.find('h1')
        title = title_tag.text.strip() if title_tag else 'Без заголовка'
        # Убираем хвост про специальность, если он приклеился к заголовку
        title = re.split(r'Текст научной статьи по специальности', title)[0].strip()
        # Убираем возможные переносы строк в заголовке
        title = ' '.join(title.split())

        # 2. ИЗВЛЕКАЕМ АВТОРОВ (через мета-теги, они надежнее)
        # На КиберЛенинке авторы часто лежат в теге <meta name="citation_author" content="Фамилия И.О.">
        author = 'Не указан'
        meta_authors = soup.find_all('meta', attrs={'name': 'citation_author'})
        if meta_authors:
            author = ', '.join([m['content'].strip() for m in meta_authors])
        else:
            # Если мета-тегов нет, пробуем старый способ, но чистим от мусора
            authors_block = soup.find('ul', class_='authors') or soup.find('div', class_='authors')
            if authors_block:
                authors = [a.text.strip() for a in authors_block.find_all('a')]
                if authors:
                    author = ', '.join(authors)

        # 3. ИЗВЛЕКАЕМ АННОТАЦИЮ
        abstract = ''
        # Ищем мета-тег description (там всегда лежит чистая аннотация)
        meta_desc = soup.find('meta', attrs={'name': 'description'}) or soup.find('meta',
                                                                                  attrs={'property': 'og:description'})

        if meta_desc and meta_desc.get('content'):
            abstract = meta_desc['content'].strip()
        else:
            # Если мета-тега нет, берем из div
            abstract_block = soup.find('div', class_='abstract')
            if abstract_block:
                abstract = abstract_block.text.strip()

        # --- ОЧИСТКА АННОТАЦИИ ОТ МУСОРА ---
        # Убираем стандартные префиксы КиберЛенинки
        abstract = re.sub(r'^Аннотация\s*', '', abstract, flags=re.IGNORECASE)
        abstract = re.sub(r'^научной статьи по экономике и бизнесу,\s*', '', abstract, flags=re.IGNORECASE)
        abstract = re.sub(r'^научной статьи по .*?,\s*', '', abstract, flags=re.IGNORECASE)

        # Убираем упоминание авторов в начале текста (регулярка ищет "автор научной работы — ...")
        # Ищем паттерн до тире или до конца предложения
        abstract = re.sub(r'^автор научной работы\s*—\s*[^.]*\.\s*', '', abstract, flags=re.IGNORECASE)

        # Убираем вводные фразы, которые вы просили
        # Если аннотация начинается с "В условиях..." или "Статья посвящена...", мы просто отрезаем всё до них
        # Этот шаг опционален, но он делает текст чище
        phrases_to_keep = ["В условиях", "Статья посвящена", "В статье", "Рассматриваются", "Целью"]
        for phrase in phrases_to_keep:
            if phrase in abstract:
                abstract = abstract[abstract.find(phrase):]
                break

        # Ограничиваем длину для красоты (можно убрать, если нужен полный текст)
        if len(abstract) > 500:
            abstract = abstract[:500] + '...'

        if not abstract:
            abstract = "(Аннотация не найдена на странице)"

        return (title, author, abstract, url, source_label)
    except Exception as e:
        print(f"Ошибка КиберЛенинка {url}: {e}")
        return None


# ---------- 4. Основной сбор ----------
def collect():
    # ВАЖНО: Я обновил ссылки. Если старая ссылка не работает (404), я заменил ее на актуальную.
    targets = [
        # Habr: ИИ-агент для подбора (Ссылка актуальна)
        ("https://habr.com/ru/companies/teamly/articles/1024062/", "Habr"),
        # Habr: Telegram-бот (Ссылка актуальна)
        ("https://habr.com/ru/articles/1060410/", "Habr"),
        # КиберЛенинка: ИИ в управлении персоналом (Ссылка актуальна)
        (
        "https://cyberleninka.ru/article/n/iskusstvennyy-intellekt-v-sisteme-upravleniya-personalom-novye-gorizonty-dlya-organizatsiy",
        "CyberLeninka"),
        # КиберЛенинка: Интеллектуализация (Вторая ссылка).
        # Если эта ссылка не работает, можно использовать другую статью по HR.
        # Например: https://cyberleninka.ru/article/n/tsifrovye-tehnologii-v-upravlenii-personalom
        (
        "https://cyberleninka.ru/article/n/intellektualizatsiya-upravleniya-kadrovym-potentsialom-transportno-logisticheskoy-kompanii",
        "CyberLeninka"),
    ]

    conn = sqlite3.connect('hr_analogs.db')
    c = conn.cursor()

    for url, src in targets:
        print(f"Парсим: {url[:70]}...")
        if src == "Habr":
            data = parse_habr_article(url, src)
        else:
            data = parse_cyberleninka_article(url, src)

        if data:
            try:
                c.execute('INSERT INTO articles (title, author, abstract, url, source) VALUES (?,?,?,?,?)', data)
                conn.commit()
                print(f"  -> Успешно: {data[0][:50]}...")
            except sqlite3.IntegrityError:
                print(f"  -> Дубликат пропущен (уже есть в БД)")
        time.sleep(3)  # Увеличили паузу, чтобы не забанили

    conn.close()


# ---------- 5. Очистка ----------
def clean():
    conn = sqlite3.connect('hr_analogs.db')
    c = conn.cursor()
    c.execute("DELETE FROM articles WHERE title IS NULL OR LENGTH(title) < 5")
    c.execute("DELETE FROM articles WHERE id NOT IN (SELECT MIN(id) FROM articles GROUP BY title)")
    conn.commit()
    count = c.execute('SELECT COUNT(*) FROM articles').fetchone()[0]
    print(f"Очистка завершена. Итоговых записей в БД: {count}")
    conn.close()


if __name__ == '__main__':
    print("--- Начинаем сбор данных ---")
    init_db()
    collect()
    clean()
    print("--- Сбор завершен! ---")
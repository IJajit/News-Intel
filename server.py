import http.server
import socketserver
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import os
import re
import base64
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
import html
import ssl
import concurrent.futures
import traceback
import shutil
import threading

_REFRESH_LOCK = threading.Lock()

try:
    from py_vapid import Vapid, utils as vapid_utils
    from cryptography.hazmat.primitives import serialization
    import pywebpush
    WEBPUSH_AVAILABLE = True
except ImportError:
    WEBPUSH_AVAILABLE = False

from news_clustering import cluster_articles, rank_clusters, jaccard_similarity, normalize_title, cluster_into_stories
from news_summarizer import summarize_content, extract_why_it_matters

# Manually load environment variables from .env file
# This is done to avoid external dependencies like python-dotenv
DOTENV_PATH = os.path.join(os.path.dirname(__file__), '.env')
if os.path.exists(DOTENV_PATH):
    with open(DOTENV_PATH, 'r') as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith('#'):
                key, value = line.split('=', 1)
                os.environ[key] = value.strip('"\'')
# Global SSL context to handle potential SSL certification issues, especially on Windows.
# Disables SSL certificate verification, which is not recommended for production in sensitive applications.
ssl_context = ssl._create_unverified_context()

# Set working directory to this file's folder to ensure static files and data are found
os.chdir(os.path.dirname(os.path.abspath(__file__)))

def load_dotenv():
    if os.path.exists('.env'):
        with open('.env', 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#'):
                    key_val = line.split('=', 1)
                    if len(key_val) == 2:
                        k, v = key_val
                        v = v.strip().strip("'\"")
                        os.environ[k.strip()] = v

# Load local environment variables from .env if present
load_dotenv()

HF_API_TOKEN = os.environ.get('HF_API_TOKEN', '')

# Create an unverified SSL context to bypass SSL certification errors on RSS feeds
try:
    ssl_context = ssl._create_unverified_context()
except AttributeError:
    ssl_context = None




PORT = 5001

SOURCES = [
  { "id": "bbc", "name": "BBC News", "url": "https://feeds.bbci.co.uk/news/rss.xml", "siteUrl": "https://www.bbc.com/" },

  { "id": "indian-express", "name": "The Indian Express", "url": "https://indianexpress.com/feed/", "siteUrl": "https://indianexpress.com/" },
  { "id": "the-print", "name": "The Print", "url": "https://news.google.com/rss/search?q=site:theprint.in", "siteUrl": "https://theprint.in/" },
  { "id": "the-guardian", "name": "The Guardian", "url": "https://www.theguardian.com/international/rss", "siteUrl": "https://www.theguardian.com/international" },
  { "id": "techcrunch", "name": "TechCrunch", "url": "https://techcrunch.com/feed/", "siteUrl": "https://techcrunch.com/" },
  { "id": "scroll", "name": "Scroll.in", "url": "https://feeds.feedburner.com/Scrollin", "siteUrl": "https://scroll.in/latest/" },
  { "id": "deccan-herald", "name": "Deccan Herald", "url": "https://www.deccanherald.com/feed/", "siteUrl": "https://www.deccanherald.com/" },
  { "id": "vox", "name": "Vox", "url": "https://www.vox.com/rss/index.xml", "siteUrl": "https://www.vox.com/" },
  { "id": "cnn", "name": "CNN", "url": "https://news.google.com/rss/search?q=site:cnn.com&hl=en-US&gl=US&ceid=US:en", "siteUrl": "https://edition.cnn.com/" },
  { "id": "reuters", "name": "Reuters", "url": "https://news.google.com/rss/search?q=site:reuters.com+when:1d&hl=en-US&gl=US&ceid=US:en", "siteUrl": "https://www.reuters.com/" },
  { "id": "bloomberg", "name": "Bloomberg", "url": "https://feeds.bloomberg.com/markets/news.rss", "siteUrl": "https://www.bloomberg.com/asia" },
  { "id": "ap-news", "name": "AP News", "url": "https://news.google.com/rss/search?q=site:apnews.com+when:1d&hl=en-US&gl=US&ceid=US:en", "siteUrl": "https://apnews.com/" },
  { "id": "al-jazeera", "name": "Al Jazeera", "url": "https://news.google.com/rss/search?q=site:aljazeera.com&hl=en-US&gl=US&ceid=US:en", "siteUrl": "https://www.aljazeera.com/" },
  { "id": "npr", "name": "NPR", "url": "https://feeds.npr.org/1001/rss.xml", "siteUrl": "https://www.npr.org/" },
  { "id": "ndtv", "name": "NDTV", "url": "https://feeds.feedburner.com/ndtvnews-latest", "siteUrl": "https://www.ndtv.com/" },
  { "id": "the-hindu", "name": "The Hindu", "url": "https://www.thehindu.com/news/feeder/default.rss", "siteUrl": "https://www.thehindu.com/" },
  { "id": "nytimes", "name": "NYT", "url": "https://rss.nytimes.com/services/xml/rss/nyt/HomePage.xml", "siteUrl": "https://www.nytimes.com/" },
  { "id": "washington-post", "name": "Washington Post", "url": "https://news.google.com/rss/search?q=site:washingtonpost.com&hl=en-US&gl=US&ceid=US:en", "siteUrl": "https://www.washingtonpost.com/" },
  { "id": "wired", "name": "Wired", "url": "https://www.wired.com/feed/rss", "siteUrl": "https://www.wired.com/" },
  { "id": "ars-technica", "name": "Ars Technica", "url": "https://feeds.arstechnica.com/arstechnica/index", "siteUrl": "https://arstechnica.com/" },
  { "id": "hacker-news", "name": "Hacker News", "url": "https://hnrss.org/frontpage", "siteUrl": "https://news.ycombinator.com/" },
  { "id": "sky-sports", "name": "Sky Sports", "url": "https://www.skysports.com/rss/12040", "siteUrl": "https://www.skysports.com/" }
]

CATEGORIES = [
  { "id": "global",     "name": "Global",     "label": "ALL NEWS",           "icon": "" },
  { "id": "technology", "name": "Technology",  "label": "TECH & INNOVATION",  "icon": "" },
  { "id": "geopolitics", "name": "Geopolitics", "label": "WORLD & POLITICS",  "icon": "" },
  { "id": "science",    "name": "Science",     "label": "SCIENCE & HEALTH",   "icon": "" },
  { "id": "culture",    "name": "Culture",     "label": "CULTURE & ARTS",     "icon": "" },
  { "id": "society",    "name": "Society",     "label": "SOCIETY & LIFESTYLE", "icon": "" },
  { "id": "sports",     "name": "Sports",      "label": "SPORTS",             "icon": "" },
  { "id": "finance",    "name": "Finance",     "label": "MARKETS & ECONOMY",  "icon": "" },
]

SUBCATEGORY_NAMES = [
    "Business, Markets & Economy",
    "Technology & Innovation",
    "Geopolitics & World News",
    "Domestic Politics & Governance",
    "Science, Health & Environment",
    "Sports",
    "Culture, Entertainment & Arts",
    "Lifestyle & Society"
]

SUBCATEGORY_KEYWORDS = {
    "Business, Markets & Economy": ['stock', 'stocks', 'market', 'markets', 'economy', 'economic', 'rate', 'rates', 'inflation', 'gdp', 'm&a', 'merger', 'earnings', 'fed', 'layoff', 'crypto', 'shares', 'gold', 'oil', 'billion', 'deal', 'finance'],
    "Technology & Innovation": ['tech', 'technology', 'ai', 'artificial intelligence', 'openai', 'microsoft', 'google', 'quantum', 'chip', 'nvidia', 'robot', 'cybersecurity', 'software', 'apple', 'meta', 'amazon'],
    "Geopolitics & World News": ['treaty', 'summit', 'diplomacy', 'military', 'defense', 'election', 'border', 'nato', 'conflict', 'war', 'putin', 'biden', 'sanctions'],
    "Domestic Politics & Governance": ['law', 'tax', 'policy', 'vote', 'court', 'parliament', 'government', 'bill', 'supreme court', 'police', 'arrest'],
    "Science, Health & Environment": ['climate', 'fda', 'healthcare', 'nasa', 'science', 'earthquake', 'tsunami', 'virus', 'biology', 'medicine', 'vaccine', 'research', 'scientific'],
    "Sports": ['match', 'world cup', 'score', 'cricket', 'football', 'player', 'tennis', 'olympics', 'championship', 'tournament'],
    "Culture, Entertainment & Arts": ['film', 'movie', 'box office', 'award', 'album', 'music', 'gaming'],
    "Lifestyle & Society": ['travel', 'real estate', 'labor', 'union', 'housing', 'crash', 'accident', 'aviation', 'airport', 'weather', 'rain', 'flood', 'storm', 'cyclone', 'monsoon']
}


def assign_subcategory(article):
    text = ((article.get('title', '') or '') + ' ' + (article.get('content', '') or '')).lower()
    for name in SUBCATEGORY_NAMES:
        kws = SUBCATEGORY_KEYWORDS.get(name, [])
        if contains_word_boundary(text, kws):
            return name
    return "Lifestyle & Society"

def decode_google_news_url(url):
    try:
        match = re.search(r'news\.google\.com/(?:rss/)?articles/([^?#/]+)', url)
        if not match:
            return url
        encoded_str = match.group(1)
        # Replace URL-safe base64 characters and ensure correct padding
        encoded_str = encoded_str.replace('-', '+').replace('_', '/')
        padding = len(encoded_str) % 4
        if padding:
            encoded_str += '=' * (4 - padding)
        decoded_bytes = base64.b64decode(encoded_str)
        decoded_str = decoded_bytes.decode('utf-8', errors='ignore')
        http_match = re.search(r'(https?://[^\s\x00-\x1f\x7f-\xff]+)', decoded_str)
        if http_match:
            return http_match.group(1)
    except Exception as e:
        pass
    return url


# Use /tmp for writing data on Vercel as the deployment root is read-only
# Only redirect to /tmp when running in a genuine Linux serverless environment (non-Windows)
if (os.environ.get('VERCEL') or not os.access(os.getcwd(), os.W_OK)) and os.name != 'nt':
    DATA_DIR = '/tmp'
else:
    DATA_DIR = os.path.join(os.getcwd(), 'data')

BRIEFINGS_DIR = os.path.join(DATA_DIR, 'briefings')
os.makedirs(BRIEFINGS_DIR, exist_ok=True)

SUBSCRIPTIONS_FILE = os.path.join(DATA_DIR, 'subscriptions.json')
VAPID_KEYS_FILE = os.path.join(DATA_DIR, 'vapid_keys.json')

def get_or_create_vapid_keys(filepath=None):
    if not filepath:
        filepath = VAPID_KEYS_FILE
    
    # 1. Check environment variables first
    env_pub = os.environ.get('VAPID_PUBLIC_KEY', '').strip()
    env_priv = os.environ.get('VAPID_PRIVATE_KEY', '').strip()
    if env_pub and env_priv:
        return env_pub, env_priv

    # 2. Check local/specified file
    if os.path.exists(filepath):
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if data.get('public_key') and data.get('private_key'):
                    return data['public_key'], data['private_key']
        except Exception as e:
            print(f"Error reading VAPID keys from {filepath}: {e}")

    # 3. Check committed vapid_keys.json in project root (critical for stateless Vercel containers)
    root_keys_file = os.path.join(os.path.dirname(__file__), 'vapid_keys.json')
    if os.path.exists(root_keys_file) and root_keys_file != filepath:
        try:
            with open(root_keys_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if data.get('public_key') and data.get('private_key'):
                    return data['public_key'], data['private_key']
        except Exception as e:
            print(f"Error reading VAPID keys from {root_keys_file}: {e}")

    # 4. Check data/ fallback
    seed_keys_file = os.path.join(os.path.dirname(__file__), 'data', 'vapid_keys.json')
    if os.path.exists(seed_keys_file) and seed_keys_file != filepath:
        try:
            with open(seed_keys_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                if data.get('public_key') and data.get('private_key'):
                    return data['public_key'], data['private_key']
        except Exception:
            pass

    # 5. Generate new VAPID keys if pywebpush is available
    if not WEBPUSH_AVAILABLE:
        return "", ""

    v = Vapid()
    v.generate_keys()
    raw = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    pub_b64 = vapid_utils.b64urlencode(raw)
    priv_pem = v.private_pem().decode('utf-8')

    try:
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump({'public_key': pub_b64, 'private_key': priv_pem}, f, indent=2)
    except Exception as e:
        print(f"Error saving VAPID keys to {filepath}: {e}")

    return pub_b64, priv_pem

def get_kv_credentials():
    url = os.environ.get('KV_REST_API_URL') or os.environ.get('UPSTASH_REDIS_REST_URL') or ''
    token = os.environ.get('KV_REST_API_TOKEN') or os.environ.get('UPSTASH_REDIS_REST_TOKEN') or ''
    return url.rstrip('/'), token

def kv_get(key):
    url, token = get_kv_credentials()
    if not url or not token:
        return None
    try:
        req = urllib.request.Request(f"{url}/get/{key}", headers={'Authorization': f'Bearer {token}'})
        kwargs = {'timeout': 5}
        if ssl_context:
            kwargs['context'] = ssl_context
        with urllib.request.urlopen(req, **kwargs) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            res = data.get('result')
            if isinstance(res, str):
                try:
                    return json.loads(res)
                except Exception:
                    return res
            return res
    except Exception as e:
        print(f"[KV] Error getting key {key}: {e}")
        return None

def kv_set(key, value):
    url, token = get_kv_credentials()
    if not url or not token:
        return False
    try:
        val_str = json.dumps(value) if not isinstance(value, str) else value
        body = json.dumps(["SET", key, val_str]).encode('utf-8')
        req = urllib.request.Request(url, data=body, headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json'
        }, method='POST')
        kwargs = {'timeout': 5}
        if ssl_context:
            kwargs['context'] = ssl_context
        with urllib.request.urlopen(req, **kwargs) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return bool(data.get('result'))
    except Exception as e:
        print(f"[KV] Error setting key {key}: {e}")
        return False

def load_subscriptions(filepath=None):
    if not filepath:
        filepath = SUBSCRIPTIONS_FILE

    # 1. Try Vercel KV / Upstash Redis if configured
    kv_subs = kv_get("push_subscriptions")
    if isinstance(kv_subs, list):
        try:
            os.makedirs(os.path.dirname(filepath), exist_ok=True)
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(kv_subs, f, indent=2, ensure_ascii=False)
        except Exception:
            pass
        return kv_subs

    # 2. Fall back to local file
    if not os.path.exists(filepath):
        fallback = os.path.join(os.path.dirname(__file__), 'data', 'subscriptions.json')
        if os.path.exists(fallback):
            filepath = fallback
        else:
            return []
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except Exception as e:
        print(f"Error loading subscriptions from {filepath}: {e}")
        return []

def save_subscription(sub_data, filepath=None):
    if not filepath:
        filepath = SUBSCRIPTIONS_FILE
    subs = load_subscriptions(filepath)
    endpoint = sub_data.get('endpoint')
    if not endpoint:
        return
    subs = [s for s in subs if s.get('endpoint') != endpoint]
    subs.append(sub_data)

    # Persist to Vercel KV if available
    kv_set("push_subscriptions", subs)

    # Always persist locally
    try:
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(subs, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Error saving subscriptions to {filepath}: {e}")

def remove_subscription(endpoint, filepath=None):
    if not filepath:
        filepath = SUBSCRIPTIONS_FILE
    subs = load_subscriptions(filepath)
    new_subs = [s for s in subs if s.get('endpoint') != endpoint]

    # Persist to Vercel KV if available
    kv_set("push_subscriptions", new_subs)

    try:
        os.makedirs(os.path.dirname(filepath), exist_ok=True)
        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(new_subs, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Error updating subscriptions in {filepath}: {e}")


def parse_iso(iso_str):
    if not iso_str:
        return None
    if iso_str.endswith('Z'):
        iso_str = iso_str[:-1] + '+00:00'
    try:
        return datetime.fromisoformat(iso_str)
    except Exception:
        return None

def parse_date(date_str):
    if not date_str:
        return None
    try:
        return parsedate_to_datetime(date_str)
    except Exception:
        pass
    try:
        return parse_iso(date_str)
    except Exception:
        pass
    return None

def filter_articles_by_hours(articles, max_hours=1.0, current_time=None):
    if not current_time:
        current_time = datetime.now(timezone.utc)
    filtered = []
    cutoff = current_time - timedelta(hours=max_hours)
    for art in articles:
        dt = parse_iso(art.get('published_at')) or parse_date(art.get('published_at'))
        if dt:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= cutoff:
                filtered.append(art)
    return filtered

def fetch_feed(source):
    try:
        req = urllib.request.Request(
            source['url'],
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/115.0',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.5',
                'Connection': 'keep-alive'
            }
        )
        
        # Use unverified SSL context to bypass SSL certification errors on Windows
        kwargs = {'timeout': 2.5}
        if ssl_context:
            kwargs['context'] = ssl_context
            
        with urllib.request.urlopen(req, **kwargs) as response:
            xml_data = response.read()

        xml_str = xml_data.decode('utf-8', errors='ignore')
        xml_str = re.sub(r'&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#[xX][0-9a-fA-F]+;)', '&amp;', xml_str)

        root = ET.fromstring(xml_str)
        items = []

        # Try standard RSS <item> tags first
        rss_items = root.findall('.//item')
        if rss_items:
            for item in rss_items:
                title = item.find('title')
                link = item.find('link')
                pub_date = item.find('pubDate')
                desc = item.find('description')
                content_enc = item.find('{http://purl.org/rss/1.0/modules/content/}encoded')

                title_text = (title.text if (title is not None and title.text is not None) else "").strip()
                link_text = (link.text if (link is not None and link.text is not None) else "").strip()
                pub_date_text = (pub_date.text if (pub_date is not None and pub_date.text is not None) else "").strip()

                # Prefer content:encoded (full body) over <description> (summary)
                if content_enc is not None and content_enc.text is not None:
                    raw_content = content_enc.text
                elif desc is not None and desc.text is not None:
                    raw_content = desc.text
                else:
                    raw_content = ""
                
                # Strip style and script tag contents first
                raw_content = re.sub(r'<style\b[^>]*>([\s\S]*?)<\/style>', ' ', raw_content, flags=re.IGNORECASE)
                raw_content = re.sub(r'<script\b[^>]*>([\s\S]*?)<\/script>', ' ', raw_content, flags=re.IGNORECASE)
                
                desc_clean = re.sub('<[^<]+?>', '', raw_content)

                if "news.google.com/rss/articles/" in link_text or "news.google.com/articles/" in link_text:
                    link_text = decode_google_news_url(link_text)

                is_feed_url = False
                if not link_text:
                    is_feed_url = True
                elif link_text == source['url']:
                    is_feed_url = True
                elif link_text.endswith('/feed') or link_text.endswith('/feed/') or link_text.endswith('/rss.xml') or link_text.endswith('/rss'):
                    is_feed_url = True

                if is_feed_url:
                    link_text = source['siteUrl']

                items.append({
                    'sourceId': source['id'],
                    'sourceName': source['name'],
                    'title': title_text,
                    'link': link_text,
                    'pubDate': pub_date_text,
                    'content': desc_clean
                })
        else:
            ns = {'atom': 'http://www.w3.org/2005/Atom'}
            atom_entries = root.findall('.//atom:entry', ns)
            for entry in atom_entries:
                title = entry.find('atom:title', ns)
                link = entry.find('atom:link', ns)
                pub_date_elem = entry.find('atom:published', ns)
                pub_date = pub_date_elem if pub_date_elem is not None else entry.find('atom:updated', ns)
                desc_elem = entry.find('atom:summary', ns)
                desc = desc_elem if desc_elem is not None else entry.find('atom:content', ns)

                title_text = (title.text if (title is not None and title.text is not None) else "").strip()
                link_text = (link.attrib.get('href') if (link is not None) else "").strip()
                pub_date_text = (pub_date.text if (pub_date is not None and pub_date.text is not None) else "").strip()
                desc_text = (desc.text if (desc is not None and desc.text is not None) else "").strip()

                desc_clean = re.sub('<[^<]+?>', '', desc_text)

                if "news.google.com/rss/articles/" in link_text or "news.google.com/articles/" in link_text:
                    link_text = decode_google_news_url(link_text)

                is_feed_url = False
                if not link_text:
                    is_feed_url = True
                elif link_text == source['url']:
                    is_feed_url = True
                elif link_text.endswith('/feed') or link_text.endswith('/feed/') or link_text.endswith('/rss.xml') or link_text.endswith('/rss'):
                    is_feed_url = True

                if is_feed_url:
                    link_text = source['siteUrl']

                items.append({
                    'sourceId': source['id'],
                    'sourceName': source['name'],
                    'title': title_text,
                    'link': link_text,
                    'pubDate': pub_date_text,
                    'content': desc_clean
                })

        return items
    except Exception as e:
        print(f"Error fetching feed {source['name']} ({source['url']}): {e}")
        return []

def scrape_article_description(art):
    """Scrape article content from its URL if not already present or too thin.
    Tries meta description, og:description, twitter:description, then body <p> tags."""
    existing = (art.get('content') or '').strip()
    title = (art.get('title') or '').strip()
    url = art.get('link')
    
    # Skip scraping only if we already have substantial content (>200 chars and not equal to title)
    if existing and len(existing) > 200 and existing.lower() != title.lower():
        return art
    if not url:
        art.setdefault('content', title)
        return art
    # Skip known 403-blocking domains to avoid scraping latency and errors
    if any(domain in url for domain in ['nytimes.com', 'ndtv.com', 'wsj.com', 'bloomberg.com']):
        if not existing:
            art['content'] = title
        return art
    try:
        req = urllib.request.Request(
            url,
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
                'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
                'Accept-Language': 'en-US,en;q=0.9',
                'Referer': 'https://www.google.com/'
            }
        )
        kwargs = {'timeout': 4}
        if ssl_context:
            kwargs['context'] = ssl_context
        with urllib.request.urlopen(req, **kwargs) as response:
            html_bytes = response.read(250000)
            html_str = html_bytes.decode('utf-8', errors='ignore')

            desc = ''
            # Try multiple meta tags
            meta_patterns = [
                r'<meta\s+[^>]*name=["\'](?:description|twitter:description)["\']\s+content=["\']([^"\']{30,})["\']',
                r'<meta\s+[^>]*content=["\']([^"\']{30,})["\']\s+name=["\'](?:description|twitter:description)["\']',
                r'<meta\s+[^>]*property=["\'](?:og:description|twitter:description)["\']\s+content=["\']([^"\']{30,})["\']',
                r'<meta\s+[^>]*content=["\']([^"\']{30,})["\']\s+property=["\'](?:og:description|twitter:description)["\']'
            ]
            for pat in meta_patterns:
                match = re.search(pat, html_str, re.IGNORECASE)
                if match:
                    desc = html.unescape(match.group(1).strip())
                    break

            # Fallback: extract body <p> text (for Indian Express, Al Jazeera, Reuters, BBC, CNN, etc.)
            stripped = re.sub(r'<(style|script|header|footer|nav)[^>]*>[\s\S]*?</\1>', ' ', html_str, flags=re.IGNORECASE)
            paragraphs = re.findall(r'<p[^>]*>([^<]{30,})</p>', stripped, re.IGNORECASE)
            paragraphs = [html.unescape(re.sub(r'<[^>]+>', '', p)).strip() for p in paragraphs]
            paragraphs = [p for p in paragraphs if len(p) > 30 and p.lower() != title.lower()]
            
            if paragraphs:
                body_text = ' '.join(paragraphs[:6])
                if len(body_text) > len(desc):
                    desc = body_text

            if desc and len(desc) > len(existing):
                art['content'] = desc[:2500]
    except Exception as e:
        print(f"[SCRAPE] Error scraping content for {url}: {e}")
    
    if not art.get('content') or len(art.get('content', '').strip()) < 20:
        art['content'] = title
    return art

def get_filtered_articles(grounded_time_str, max_hours=24.0):
    grounded_dt = parse_iso(grounded_time_str)
    if not grounded_dt:
        grounded_dt = datetime.now(timezone.utc)
    elif grounded_dt.tzinfo is None:
        grounded_dt = grounded_dt.replace(tzinfo=timezone.utc)

    all_articles = []
    # Fetch RSS feeds concurrently to prevent slow sequential timeouts
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(SOURCES)) as executor:
        future_to_src = {executor.submit(fetch_feed, src): src for src in SOURCES}
        try:
            for future in concurrent.futures.as_completed(future_to_src, timeout=7):
                try:
                    all_articles.extend(future.result())
                except Exception as e:
                    src = future_to_src[future]
                    print(f"Error in parallel fetch of {src['name']}: {e}")
        except concurrent.futures.TimeoutError:
            print("[RSS] Parallel feed fetch hit 7s cap; proceeding with collected articles.")

    filtered = []
    seen_keys = set()

    for art in all_articles:
        key = art['link'] or art['title']
        if key in seen_keys:
            continue

        pub_dt = parse_date(art['pubDate'])
        if not pub_dt:
            continue

        if pub_dt.tzinfo is None:
            pub_dt = pub_dt.replace(tzinfo=timezone.utc)

        diff = grounded_dt - pub_dt
        diff_hours = diff.total_seconds() / 3600.0

        # Strictly enforce last 24 hours (-0.5h buffer for minor server clock skew)
        if -0.5 <= diff_hours <= max_hours:
            seen_keys.add(key)
            filtered.append(art)

    # Scrape description for articles with no or thin content in parallel (limit to top 20 to avoid execution timeouts)
    thin_content_articles = [
        art for art in filtered
        if not art.get('content') or len((art.get('content') or '').strip()) < 120
    ]
    if thin_content_articles:
        to_scrape = thin_content_articles[:10]
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(to_scrape), 10)) as executor:
            list(executor.map(scrape_article_description, to_scrape))

    def get_pub_time(a):
        dt = parse_date(a['pubDate'])
        return dt.timestamp() if dt else 0

    filtered.sort(key=get_pub_time, reverse=True)
    return filtered

def contains_word_boundary(text, keywords):
    for kw in keywords:
        pattern = r'\b' + re.escape(kw) + r'\b'
        if re.search(pattern, text, re.IGNORECASE):
            return True
    return False

def is_sentence_boundary(text, match_start, match_end):
    # Get the word before the punctuation
    preceding_text = text[:match_start]
    word_match = re.search(r'\b([a-zA-Z0-9.\u0080-\uffff]+)$', preceding_text)
    if not word_match:
        return True
    word = word_match.group(1).lower().strip('.')
    
    # List of common abbreviations (lowercase, without dots)
    abbreviations = {
        'us', 'uk', 'vs', 'dr', 'mr', 'ms', 'mrs', 'co', 'inc', 'ltd', 'corp', 
        'am', 'pm', 'jan', 'feb', 'mar', 'apr', 'jun', 'jul', 'aug', 'sep', 
        'oct', 'nov', 'dec', 'org', 'gov', 'edu', 'st', 'ave', 'rd', 'prof', 
        'gen', 'col', 'sen', 'rep', 'approx', 'etc', 'al', 'ie', 'eg'
    }
    
    if word in abbreviations:
        return False
        
    # If the preceding word is a single uppercase letter (initial)
    last_word = word_match.group(1)
    if len(last_word) == 1 and last_word.isupper():
        return False
        
    # If it has dots inside it like "u.s"
    if '.' in last_word.strip('.'):
        return False
        
    return True

def clean_content(text):
    """Strip RSS artifacts: 'Continue reading', trailing ellipsis,
       leftover HTML tags, excessive whitespace, and ensure complete sentences."""
    if not text:
        return ''
    
    # Unescape HTML entities (like &nbsp;, &amp;, etc.)
    text = html.unescape(text)
    
    # Strip style and script tags along with their inner content
    text = re.sub(r'<style\b[^>]*>([\s\S]*?)<\/style>', ' ', text, flags=re.IGNORECASE)
    text = re.sub(r'<script\b[^>]*>([\s\S]*?)<\/script>', ' ', text, flags=re.IGNORECASE)
    
    # Strip any HTML tags
    text = re.sub(r'<[^>]+>', ' ', text)
    
    # Collapse whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    
    # Remove 'Continue reading' in all forms, including trailing dots/spaces
    text = re.sub(r'\bContinue\s+reading\b.*$', '', text, flags=re.IGNORECASE).strip()
    
    # Remove trailing ellipses and dots
    text = re.sub(r'\.{2,}\s*$', '', text).strip()
    text = re.sub(r'\u2026\s*$', '', text).strip()
    
    # Ensure it ends in complete sentences by truncating to the last valid punctuation mark (. ! ?)
    matches = list(re.finditer(r'[.!?]["”\'’]?(\s|$)', text))
    valid_end = -1
    for m in reversed(matches):
        if is_sentence_boundary(text, m.start(), m.end()):
            valid_end = m.end()
            break
            
    if valid_end != -1:
        text = text[:valid_end].strip()
    else:
        # If no valid sentence boundary is found, check if the string itself ends with a punctuation mark
        if not text.endswith(('.', '!', '?', '"', '”', "'", '’')):
            text = text + '.'
            
    # Final cleanup
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def truncate_to_words(text, max_words=250):
    """Truncate text to at most max_words words, cutting at the last complete sentence."""
    if not text:
        return text
    words = text.split()
    if len(words) <= max_words:
        return text
    # Truncate to max_words then find last sentence boundary
    truncated = ' '.join(words[:max_words])
    # Find last sentence-ending punctuation
    last_end = -1
    for m in re.finditer(r'[.!?]["\u201d\u2019\']?(\s|$)', truncated):
        last_end = m.end()
    if last_end > 0:
        return truncated[:last_end].strip()
    return truncated.strip()


CATEGORY_FILTER_KEYWORDS = {
    "technology": ['tech', 'technology', 'ai', 'artificial intelligence', 'openai', 'microsoft', 'google', 'quantum', 'chip', 'chips', 'semiconductor', 'nvidia', 'robot', 'robotics', 'cyber', 'cybersecurity', 'software', 'hardware', 'app', 'apps', 'startup', 'startups', 'apple', 'meta', 'amazon'],
    "geopolitics": ['treaty', 'summit', 'diplomacy', 'military', 'defense', 'defence', 'election', 'border', 'nato', 'conflict', 'war', 'sanctions', 'foreign', 'president', 'prime minister', 'minister', 'parliament', 'government', 'vote', 'policy', 'law', 'legislation', 'diplomatic', 'ambassador', 'putin', 'biden', 'trump', 'zelensky', 'ukraine', 'russia', 'china', 'iran', 'israel', 'nuclear', 'missile', 'troop', 'army', 'navy'],
    "science": ['climate', 'fda', 'healthcare', 'nasa', 'science', 'scientists', 'research', 'study', 'earthquake', 'tsunami', 'virus', 'vaccine', 'drug', 'treatment', 'patient', 'disease', 'discover', 'planet', 'space', 'climate change', 'global warming', 'emission', 'renewable', 'solar', 'wind'],
    "culture": ['film', 'movie', 'box office', 'award', 'album', 'music', 'gaming', 'game', 'artist', 'art', 'exhibition', 'museum', 'book', 'author', 'celebrity', 'hollywood', 'bollywood', 'entertainment', 'tv', 'television', 'streaming', 'netflix', 'actor', 'actress', 'director'],
    "society": ['travel', 'real estate', 'housing', 'labor', 'union', 'crash', 'accident', 'aviation', 'airport', 'education', 'school', 'university', 'protest', 'strike', 'immigration', 'refugee', 'migrant', 'crime', 'police', 'court', 'rights', 'equality', 'welfare', 'poverty', 'homeless', 'suicide', 'mental health', 'weather', 'rain', 'flood', 'storm', 'cyclone', 'monsoon'],
    "sports": ['match', 'world cup', 'score', 'game', 'games', 'cricket', 'football', 'soccer', 'player', 'players', 'transfer', 'injury', 'league', 'tennis', 'olympics', 'olympic', 'athlete', 'athletes', 'championship', 'tournament', 'final', 'semi-final', 'win', 'won', 'defeat', 'lost', 'cup', 'goal', 'fifa', 'nba', 'nfl'],
    "finance": ['stock', 'stocks', 'market', 'markets', 'economy', 'economic', 'rate', 'rates', 'inflation', 'gdp', 'merger', 'mergers', 'earnings', 'fed', 'layoff', 'layoffs', 'funding', 'ipo', 'crypto', 'shares', 'gold', 'oil', 'price', 'prices', 'billion', 'million', 'deal', 'finance', 'fiscal', 'revenue', 'profit', 'losses', 'securities', 'dividend', 'bank', 'banking', 'loan', 'debt', 'budget']
}


def filter_by_category(articles, category):
    if category == 'global':
        return articles

    filtered = []
    kws = CATEGORY_FILTER_KEYWORDS.get(category, [])

    for art in articles:
        text = ((art.get('title', '') or '') + ' ' + (art.get('content', '') or '')).lower()
        if contains_word_boundary(text, kws):
            filtered.append(art)

    return filtered


def get_pub_time(art):
    dt = parse_date(art.get('pubDate', ''))
    return dt.timestamp() if dt else 0


SOURCE_AUTHORITY = {
    'bbc': 3, 'reuters': 3, 'ap-news': 3, 'nytimes': 3, 'washington-post': 3,
    'bloomberg': 3, 'the-guardian': 3, 'cnn': 2, 'npr': 2, 'al-jazeera': 2,
    'wired': 2, 'ars-technica': 2, 'techcrunch': 2, 'vox': 2,
    'indian-express': 2, 'the-hindu': 2, 'ndtv': 2, 'deccan-herald': 2,
    'the-print': 2, 'scroll': 1, 'sky-sports': 1, 'hacker-news': 1
}

URGENCY_KW_SCORE = [
    ('breaking', 2.0), ('crisis', 1.8), ('emergency', 1.8), ('confirmed', 1.5),
    ('developing', 1.5), ('death', 1.5), ('deaths', 1.5), ('attack', 1.5),
    ('war', 1.8), ('crash', 1.5), ('disaster', 1.8), ('killed', 1.8),
    ('injured', 1.5), ('collapse', 1.5), ('warning', 1.2), ('urgent', 2.0),
    ('explosion', 1.8), ('strike', 1.3), ('military', 1.0), ('nuclear', 1.5),
    ('evacuate', 1.5), ('evacuation', 1.5), ('catastrophe', 2.0), ('fatal', 1.8),
    ('deadly', 1.8), ('critical', 1.3), ('halt', 1.0), ('suspend', 1.0),
    ('recall', 1.0), ('warning', 1.2), ('sanction', 1.2), ('verdict', 1.0),
    ('indict', 1.5), ('arrest', 1.0), ('ban', 1.0), ('approves', 0.8),
    ('launch', 0.6), ('unveils', 0.6), ('releases', 0.5), ('surge', 0.8),
    ('plunge', 0.8), ('record', 0.7), ('breakthrough', 1.2), ('discover', 0.8)
]


def compute_significance(article, grounded_dt):
    score = 0.0

    source_id = article.get('sourceId', '')
    authority = SOURCE_AUTHORITY.get(source_id, 1)
    score += authority * 0.8

    pub_dt = parse_date(article.get('pubDate', ''))
    if pub_dt and grounded_dt:
        if pub_dt.tzinfo is None:
            pub_dt = pub_dt.replace(tzinfo=timezone.utc)
        diff_hours = (grounded_dt - pub_dt).total_seconds() / 3600.0
        if diff_hours <= 1:
            score += 2.5
        elif diff_hours <= 3:
            score += 2.0
        elif diff_hours <= 6:
            score += 1.5
        elif diff_hours <= 12:
            score += 1.0
        elif diff_hours <= 18:
            score += 0.5
        else:
            score += 0.2

    title_lower = (article.get('title', '') or '').lower()
    content_lower = (article.get('content', '') or '').lower()
    text = title_lower + ' ' + content_lower
    kw_score = 0.0
    for kw, val in URGENCY_KW_SCORE:
        if kw in text:
            kw_score += val
    score += min(kw_score, 2.5)

    score = max(0.0, min(score, 10.0))
    return round(score, 1)


def compute_article_significance(articles, grounded_dt):
    if not articles:
        return articles

    clusters = cluster_articles(articles)
    cluster_coverage = {}
    for cluster in clusters:
        rep_title = cluster.get('representative_title', '')
        source_count = cluster.get('source_count', 1)
        for art in cluster.get('articles', []):
            key = art.get('link') or art.get('title', '')
            cluster_coverage[key] = source_count

    for art in articles:
        base_score = compute_significance(art, grounded_dt)
        key = art.get('link') or art.get('title', '')
        coverage_bonus = cluster_coverage.get(key, 1)
        if coverage_bonus >= 3:
            base_score += 1.5
        elif coverage_bonus >= 2:
            base_score += 0.8
        base_score = max(0.0, min(base_score, 10.0))
        art['significance'] = round(base_score, 1)

    return articles


def _dedup_articles_by_similarity(articles, threshold=0.4):
    if not articles:
        return []
    deduped = []
    seen_tokens = []
    for art in articles:
        tokens, _, _ = normalize_title(art.get('title', ''))
        is_dup = False
        for existing in seen_tokens:
            if jaccard_similarity(tokens, existing) >= threshold:
                is_dup = True
                break
        if not is_dup:
            seen_tokens.append(tokens)
            deduped.append(art)
    return deduped


def generate_briefing_text(category, articles, grounded_time_str):
    parsed_gdt = parse_iso(grounded_time_str)
    if parsed_gdt:
        ist_tz = timezone(timedelta(hours=5, minutes=30))
        parsed_gdt_ist = parsed_gdt.astimezone(ist_tz)
        formatted_date = parsed_gdt_ist.strftime('%A, %B %d, %Y, %I:%M:%S %p IST')
    else:
        formatted_date = grounded_time_str

    if not articles:
        return f"""Live Briefing for: {formatted_date}

# The Headline

- **No Breaking News:** No stories met the strict 24-hour recency filter for sector: {category.upper()} at this time.

# Today's Top Stories

- **Summarizer Standby**
  The summarizer is scanning all {len(SOURCES)} verified feeds.
  *Why it matters:* Feed updates are continuously monitored.

# Category Breakdown

### SYSTEM STATUS
- Sector {category.upper()} is active but no stories passed the 24-hour filter.

# Quick Hits
- Scan completed. Feeds active."""

    clusters = cluster_articles(articles)
    ranked = rank_clusters(clusters)

    all_ranked_articles = []
    for cluster in ranked:
        for art in cluster["articles"]:
            all_ranked_articles.append(art)

    already_seen_urls = set()
    ranked_deduped = []
    for art in all_ranked_articles:
        key = art.get('link') or art.get('title', '')
        if key not in already_seen_urls:
            already_seen_urls.add(key)
            ranked_deduped.append(art)

    ranked_deduped.sort(key=get_pub_time, reverse=True)

    headline_articles = ranked_deduped[:3]
    headline_ids = set(id(a) for a in headline_articles)

    top_candidates = []
    if ranked:
        for cluster in ranked:
            for art in cluster["articles"]:
                if id(art) not in headline_ids:
                    top_candidates.append(art)
                    if len(top_candidates) >= 3:
                        break
            if len(top_candidates) >= 3:
                break

    if not top_candidates:
        top_candidates = [a for a in ranked_deduped if id(a) not in headline_ids][:3]

    top_story_articles = top_candidates[:3]
    top_ids = set(id(a) for a in top_story_articles)

    remaining = [a for a in ranked_deduped if id(a) not in headline_ids and id(a) not in top_ids]

    if category == 'homepage':
        def make_homepage_headline_bullet(art):
            raw_content = art.get('content', '') or ''
            cleaned = clean_content(raw_content)
            brief = summarize_content(cleaned, art.get('title', ''), ssl_context, HF_API_TOKEN)
            return f"- {brief}"

        headline_bullets = []
        for a in headline_articles[:5]:
            headline_bullets.append(make_homepage_headline_bullet(a))
        headline_text = "\n".join(headline_bullets) if headline_bullets else "- No critical headlines at this moment."

        top_stories_list = []
        for a in top_story_articles[:3]:
            raw_content = a.get('content', '') or ''
            cleaned = clean_content(raw_content)
            brief = summarize_content(cleaned, a.get('title', ''), ssl_context, HF_API_TOKEN)
            why = extract_why_it_matters(raw_content, a.get('title', '')) or "Critical security and operational updates are ongoing."
            top_stories_list.append(f"{a.get('title', '')}\n{brief} Why it matters: {why}")
        top_stories_text = "\n\n".join(top_stories_list) if top_stories_list else "No top stories identified for this session."

        cat_grouped = {name: [] for name in SUBCATEGORY_NAMES}
        for a in remaining:
            text = (a.get('title', '') + " " + (a.get('content', '') or '')).lower()
            matched = False
            for cat_name in SUBCATEGORY_NAMES:
                kws = SUBCATEGORY_KEYWORDS.get(cat_name, [])
                if contains_word_boundary(text, kws):
                    cat_grouped[cat_name].append(a)
                    matched = True
                    break
            if not matched:
                cat_grouped["Lifestyle & Society"].append(a)

        for cat_name in SUBCATEGORY_NAMES:
            cat_grouped[cat_name] = _dedup_articles_by_similarity(cat_grouped[cat_name])

        breakdown_list = []
        for cat_name in SUBCATEGORY_NAMES:
            arts = cat_grouped[cat_name]
            if arts:
                breakdown_list.append(cat_name)
                for a in arts[:4]:
                    raw_content = a.get('content', '') or ''
                    cleaned = clean_content(raw_content)
                    brief = summarize_content(cleaned, a.get('title', ''), ssl_context, HF_API_TOKEN)
                    breakdown_list.append(brief)
                breakdown_list.append("")
        breakdown_text = "\n".join(breakdown_list).strip()

        quick_hits_list = []
        quick_source = remaining[-4:] if len(remaining) > 4 else remaining
        for a in quick_source:
            raw_content = a.get('content', '') or ''
            cleaned = clean_content(raw_content)
            brief = summarize_content(cleaned, a.get('title', ''), ssl_context, HF_API_TOKEN)
            quick_hits_list.append(f"Fact update: {brief}")
        quick_hits_text = "\n".join(quick_hits_list) if quick_hits_list else "No additional stories in this cycle."

        return f"""Live Briefing for: {formatted_date}

The Headline
{headline_text}

Today's Top Stories
{top_stories_text}

{breakdown_text}

Quick Hits
{quick_hits_text}"""

    def make_article_bullet(art, detail_level="brief"):
        raw_content = art.get('content', '') or ''
        cleaned = clean_content(raw_content)
        brief = summarize_content(cleaned, art.get('title', ''), ssl_context, HF_API_TOKEN)
        link = art.get('link', '')
        source = art.get('sourceName', '')
        if detail_level == "brief":
            return f"- **{art.get('title', '')}** ([{source}]({link}))\n  {brief}"
        else:
            why = extract_why_it_matters(raw_content, art.get('title', ''))
            if why:
                return f"- **{art.get('title', '')}** ([{source}]({link}))\n  {brief}\n  *Why it matters:* {why}"
            else:
                return f"- **{art.get('title', '')}** ([{source}]({link}))\n  {brief}"

    headline_bullets = []
    for a in headline_articles[:3]:
        headline_bullets.append(make_article_bullet(a, "brief"))
    headline_text = "\n\n".join(headline_bullets) if headline_bullets else "- No critical headlines at this moment."

    top_bullets = []
    for a in top_story_articles[:3]:
        top_bullets.append(make_article_bullet(a, "detailed"))
    top_stories_text = "\n\n".join(top_bullets) if top_bullets else "- No top stories identified for this session."

    cat_grouped = {name: [] for name in SUBCATEGORY_NAMES}
    for a in remaining:
        text = (a.get('title', '') + " " + (a.get('content', '') or '')).lower()
        matched = False
        for cat_name in SUBCATEGORY_NAMES:
            kws = SUBCATEGORY_KEYWORDS.get(cat_name, [])
            if contains_word_boundary(text, kws):
                cat_grouped[cat_name].append(a)
                matched = True
                break
        if not matched:
            cat_grouped["Lifestyle & Society"].append(a)

    for cat_name in SUBCATEGORY_NAMES:
        cat_grouped[cat_name] = _dedup_articles_by_similarity(cat_grouped[cat_name])

    breakdown_bullets = []
    for cat_name in SUBCATEGORY_NAMES:
        arts = cat_grouped[cat_name]
        if arts:
            breakdown_bullets.append(f"### {cat_name}")
            list_items = []
            for a in arts[:8]:
                list_items.append(make_article_bullet(a, "brief"))
            breakdown_bullets.append("\n\n".join(list_items))

    breakdown_text = "\n\n".join(breakdown_bullets) if breakdown_bullets else "### SYSTEM STATUS\n- All sectors active and scanned."

    quick_hits = []
    quick_source = remaining[-6:] if len(remaining) > 6 else remaining
    for a in quick_source:
        link = a.get('link', '')
        source = a.get('sourceName', '')
        quick_hits.append(f"- **{a.get('title', '')}** ([{source}]({link}))")
    quick_hits_text = "\n".join(quick_hits) if quick_hits else "- No additional stories in this cycle."

    return f"""Live Briefing for: {formatted_date}

# The Headline

{headline_text}

# Today's Top Stories

{top_stories_text}

# Category Breakdown

{breakdown_text}

# Quick Hits

{quick_hits_text}"""

def build_story_prompt(story):
    category = story.get('category', 'General')
    primary_headline = story.get('primary_headline', '')
    sources = story.get('sources', [])

    sources_text = ""
    for src in sources:
        ts = src.get('published_at', '')
        content = src.get('content', '') or ''
        sources_text += f"Source: {src['source_name']} | Published: {ts}\n{content}\n---\n"

    prompt = f"""You are a news editor writing a single synthesized brief for a story, based on multiple source articles covering the same event.

TASK:
Write one cohesive brief of 150-200 words that synthesizes the information across ALL provided sources below. Do not summarize each source separately — merge the facts into one unified narrative, as if you are the most well-informed reporter on this story.

RULES:
- If sources agree on a fact, state it plainly once.
- If sources add different details (numbers, quotes, context, reactions), weave them in — don't repeat the same fact from each source.
- If sources conflict on a fact (e.g. different casualty counts, different figures), note the discrepancy briefly rather than picking one arbitrarily.
- Do not attribute every sentence to a specific outlet (no "According to Reuters..."). Write it as a clean editorial brief, not a source-by-source roundup.
- Lead with the most important, most recent development. Background/context comes after, only if space allows.
- No filler openers ("In a significant development..."). Start directly with the news.
- Target length: 150-200 words. Do not pad to hit the minimum — if the sources genuinely don't support 150 words of substance, write less rather than fabricate detail.
- Do not editorialize or add opinion not supported by the sources.

STORY CATEGORY: {category}
PRIMARY HEADLINE: {primary_headline}

SOURCES:
{sources_text}

Output only the brief text. No headers, no preamble, no source list."""
    return prompt


def call_groq_structured(api_key, prompt, model="llama-3.3-70b-versatile", attempt_label="attempt"):
    """Call Groq API (free, open-source models) with structured JSON output."""
    url = "https://api.groq.com/openai/v1/chat/completions"

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a news editor. Always respond in valid JSON only, with no markdown formatting or extra text. The JSON must have exactly two fields: 'brief' (string containing the news brief) and 'word_count' (integer)."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.3,
        "response_format": {"type": "json_object"}
    }

    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}'
        },
        method='POST'
    )

    try:
        with urllib.request.urlopen(req, timeout=60) as response:
            res_data = json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='replace')
        print(f"[Groq {attempt_label}] HTTP {e.code}: {body[:300]}")
        if e.code in (401, 403):
            print(f"[Groq {attempt_label}] *** API KEY REJECTED — check GROQ_API_KEY env var ***")
        elif e.code == 429:
            print(f"[Groq {attempt_label}] *** RATE LIMITED ***")
        raise
    except Exception as e:
        print(f"[Groq {attempt_label}] Network/HTTP error: {e}")
        raise

    try:
        raw_text = res_data['choices'][0]['message']['content']
    except (KeyError, IndexError):
        print(f"[Groq {attempt_label}] Unexpected response structure: {json.dumps(res_data)[:500]}")
        raise

    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as e:
        print(f"[Groq {attempt_label}] JSON parse failed: {e}. Raw text: {raw_text[:500]}")
        raise

    brief = parsed.get('brief', '')
    wc = parsed.get('word_count', 0)
    print(f"[Groq {attempt_label}] Success — brief={len(brief)} chars, reported_word_count={wc}")
    return brief, wc


def validate_brief(brief_text):
    if not brief_text or not brief_text.strip():
        return False, "empty brief"
    wc = len(brief_text.strip().split())
    if wc < 130 or wc > 220:
        return False, f"word count {wc} out of range (130-220)"
    return True, wc


def _fallback_extractive(text, max_sentences=2):
    """Short extractive fallback: clean text, take first max_sentences complete sentences."""
    if not text:
        return "No details available for this story."
    text = clean_content(text)
    sentences = re.split(r'(?<=[.!?])\s+', text)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 10]
    if not sentences:
        return text[:500] if len(text) > 500 else text
    taken = []
    for s in sentences[:max_sentences]:
        taken.append(s)
    result = " ".join(taken)
    return result


def _validate_or_trim(brief_text, max_words=220):
    """Validate word count. If over max, trim to max_words. Returns (text, word_count)."""
    if not brief_text or not brief_text.strip():
        return "Brief unavailable for this story.", 5
    wc = len(brief_text.strip().split())
    if wc <= max_words:
        return brief_text.strip(), wc
    trimmed = " ".join(brief_text.strip().split()[:max_words])
    return trimmed, max_words


def _validate_brief_minmax(brief_text, min_words=130, max_words=220):
    """Validate brief is within min_words..max_words. If over max, trim.
    Returns (text, word_count, is_valid) where is_valid=False means below minimum."""
    if not brief_text or not brief_text.strip():
        return "Brief unavailable for this story.", 5, False
    wc = len(brief_text.strip().split())
    if wc < min_words:
        return brief_text.strip(), wc, False
    if wc <= max_words:
        return brief_text.strip(), wc, True
    trimmed = " ".join(brief_text.strip().split()[:max_words])
    return trimmed, max_words, True

def generate_story_brief(story, ssl_ctx, hf_token="", groq_api_key="", gemini_api_key="", use_llm=True):
    # Combine content from all clustered sources so Gemini has full context
    all_contents = []
    for s in story.get('sources', []):
        c = (s.get('content') or s.get('headline') or '').strip()
        if c:
            all_contents.append(c)
    
    combined_content = "\n\n".join(all_contents)
    if not combined_content:
        combined_content = story.get('primary_source', {}).get('content', '') or story.get('primary_headline', '')

    primary_headline = story.get('primary_headline', '')
    story_label = story.get('story_id', 'unknown')
    
    try:
        from news_summarizer import generate_deep_dive_brief, _structured_fallback
        if use_llm:
            deep_dive = generate_deep_dive_brief(combined_content, title=primary_headline, gemini_key=gemini_api_key)
        else:
            deep_dive = _structured_fallback(combined_content, title=primary_headline)
        if isinstance(deep_dive, dict):
            brief_bullets = deep_dive.get("brief", [])
            wim_bullets = deep_dive.get("why_it_matters", [])
            summary = deep_dive.get("summary", "")
            if not summary and brief_bullets:
                summary = " ".join(brief_bullets)
            summary = summary.strip()
            wc = len(summary.split())
            return {
                "brief": brief_bullets if isinstance(brief_bullets, list) else [str(brief_bullets)],
                "why_it_matters": wim_bullets if isinstance(wim_bullets, list) else [str(wim_bullets)],
                "summary": summary,
                "word_count": wc
            }
    except Exception as e:
        print(f"[BRIEF] {story_label}: Gemini Deep-Dive Brief error: {e}")

    return {
        "brief": ["Brief unavailable for this story."],
        "why_it_matters": ["Monitoring ongoing developments."],
        "summary": "Brief unavailable for this story.",
        "word_count": 5
    }


def get_system_prompt(formatted_date, category):
    return f"""You are my executive daily news summarizer. Your job is to extract the absolute latest, breaking updates from today from the provided source articles and present them in a highly scannable, zero-fluff briefing.

Grounded Timestamp (Source of Truth): {formatted_date}
Category Focus: {category.upper()}

=== STEP 1 — RECENCY FILTER (mechanical, not interpretive) ===
For every candidate story, identify its explicit published timestamp from the source. Compare it against the grounded time above.
- Discard any story whose timestamp is more than 24 hours before the grounded time.
- If a source does not show a clear timestamp, do not include it.
- Do not include recap articles, "week in review" pieces, analysis of older events, or evergreen content.
- This 24-hour rule applies uniformly.

=== STEP 2 — CATEGORY CLASSIFICATION SCOPES (follow strictly) ===
When categorizing stories, organize them according to these exact scopes to ensure accuracy:
1. **Business, Markets & Economy**: Stock markets, currencies, global finance, macroeconomic indicators (inflation, GDP), mergers & acquisitions, corporate deals, earnings reports, layoffs.
2. **Technology & Innovation**: Consumer technology, software updates, artificial intelligence (AI), semiconductor chips, hardware specifications, app releases, startup funding. (Do NOT place military/airspace breaches or public physical safety inspections here).
3. **Geopolitics & World News**: International conflicts, military actions, airspace incursions, border breaches, foreign policy, international summits, treaties, global diplomatic relations, major international disasters.
4. **Domestic Politics & Governance**: Local/national government directives, elections, legislation, judicial court rulings, official safety inspections, regulatory safety compliance enforcement (e.g. sealing non-compliant buildings, ordering audits).
5. **Science, Health & Environment**: Earthquakes, extreme weather events (floods, cyclones, heatwaves), medical/clinical research, space exploration, ecological developments, public health warnings.
6. **Sports**: Athletic matches, tournament results, player transfers, sports league news.
7. **Culture, Entertainment & Arts**: Movies, music releases, gaming news, art events, book reviews.
8. **Lifestyle & Society**: Public transit issues, travel disruptions, aviation incidents (e.g. taxiway near-misses, runway incursions), infrastructure accidents (e.g. building/warehouse collapses), real estate, labor strikes.

=== STEP 3 — FORMATTING RULES (follow exactly) ===
Structure the daily briefing EXACTLY as follows. You must separate all headers and items with double newlines. Do NOT merge headers and list items into a single line.

Live Briefing for: {formatted_date}


# The Headline

For each of the 5 to 8 biggest breaking stories from the last 24 hours, write a bullet with:
- The headline in bold, followed by a markdown hyperlink to the source in parentheses.
- A detailed and elaborate editor's brief of approximately 150-200 words (750-1000 characters), consisting of 4-6 substantive sentences summarizing the core facts of the source article.
- No emojis anywhere in the output.

Format (use exactly double newlines around header, and start list items with "- "):
- **[Story Headline]** ([Source Name](article URL))
  [Elaborate editor's brief: 4-6 sentences, approx 150-200 words. Detail what happened, who is involved, key figures, and immediate consequences.]


# Today's Top Stories

Identify the 3 single most important stories from the last 24 hours. For each:
- Lead with the headline in bold, followed by a hyperlink to the source.
- Write a detailed and elaborate editor's brief of approximately 150-200 words (750-1000 characters), consisting of 4-6 substantive sentences covering the core facts, context, and key details.
- Explicitly state "Why it matters:" followed by a substantive explanation of why the story is important, its significance, and the underlying stakes (3-4 sentences, approx 200-300 words). Do NOT just repeat facts; explain the impact and why this news is critical.

Format (all items must start flush with "- " at the same indent level):
- **[Story Headline]** ([Source Name](article URL))
  [Elaborate editor's brief: 2-3 sentences, approx 300 characters. Full context, key details, numbers, and named actors.]
  *Why it matters:* [Substantive explanation of why this story matters, its importance, stakes, and broader implications. 2-3 sentences.]


# Category Breakdown

For each relevant category below, list 5 to 10 articles from the last 24 hours. If a category has no qualifying articles, omit its H3 header entirely. Each item must:
- Start with the headline in bold followed by a hyperlink to the article source.
- Include a detailed and elaborate editor's brief of approximately 150-200 words (750-1000 characters, 4-6 sentences) below the headline providing context, key facts, and figures.
- No single-sentence bullets — every item requires substantive detail.
- No emojis.

Format (H3 headers must be capitalized exactly as written, e.g. "### Sports"):
### [Category Name]

- **[Headline]** ([Source Name](article URL))
  [Elaborate editor's brief: 4-6 sentences, approx 150-200 words.]

Available categories to use as H3 headers:
### Business, Markets & Economy
### Technology & Innovation
### Geopolitics & World News
### Domestic Politics & Governance
### Science, Health & Environment
### Sports
### Culture, Entertainment & Arts
### Lifestyle & Society


# Quick Hits

A short bulleted list of immediate facts from the last 24 hours (scores, specific numbers, product release dates, market moves). Each bullet is one concise factual sentence with a markdown hyperlink to its source.

Format:
- **[Headline/Fact]** ([Source Name](article URL))


=== TONE & CONSTRAINTS ===
- CRITICAL: Never concatenate a header directly with text (e.g. do not output "The HeadlineTwin earthquakes..."). Every header must stand alone on its own line, followed by a blank line, before the bullet points start.
- Absolutely no emojis anywhere in the output.
- Be objective, analytical, and precise. No filler phrases.
- Never hallucinate — every fact must come directly from the provided articles.
- Every article cited must include a working markdown hyperlink to its source URL.
- All three "Today's Top Stories" bullets must be formatted identically — each starting with "- " at column 0.
- NEVER truncate a description with "..." or "Continue reading". Every sentence must be complete.
- All descriptions must be full, grammatically complete sentences. Do not leave any thought unfinished.
- Every Quick Hits bullet must include a markdown hyperlink to its source article.
"""

def get_homepage_system_prompt(formatted_date):
    return f"""You are my executive daily news summarizer. Your job is to extract the absolute latest, breaking updates from today from the provided source websites and present them in a highly scannable, zero-fluff briefing.

STEP 1 — ESTABLISH GROUND TRUTH TIME (mandatory, do this first):
State this grounded timestamp explicitly at the very top of your output as "Live Briefing for: {formatted_date}" — this is your source of truth for all filtering below.

STEP 2 — RECENCY FILTER (mechanical, not interpretive):
For every candidate story, identify its explicit published timestamp from the source. Compare it against the grounded time.
- Discard any story whose timestamp is more than 12 hours before the grounded time.
- If a source doesn't show a clear timestamp, do not include it — don't assume recency.
- Do not include recap articles, "week in review" pieces, analysis of older events, or evergreen content, even if republished or resurfaced today.
- This 12-hour rule applies uniformly across every section below — there is no separate 24-hour allowance anywhere in this brief.

CATEGORIES TO TRACK:
Scan the sources specifically for live news related to these core areas:
- Business, Markets & Economy (stock indices, commodities, crypto, forex, yields, M&A, earnings, leadership, layoffs, inflation, central bank rates, employment, GDP, funding, IPOs)
- Technology & Innovation (product launches, hardware specs, software updates, AI, robotics, quantum computing, cloud, data breaches, antitrust, privacy regulation)
- Geopolitics & World News (treaties, summits, diplomacy, military updates, defense spending, global elections)
- Domestic Politics & Governance (new laws, tax changes, public policy, polling, debates, voting results, major court rulings, high-profile trials)
- Science, Health & Environment (weather events, green energy, climate policy, treatments, FDA approvals, healthcare policy, space exploration)
- Sports (scores, league rankings, transfers, player movements, injuries)
- Culture, Entertainment & Arts (film releases, box office, award shows, album drops, tours, gaming studio releases, esports)
- Lifestyle & Society (city planning, transit, real estate, remote work trends, labor, unions, travel disruptions, hospitality trends)

FORMATTING RULES:
Structure the daily briefing exactly like this:

Live Briefing for: {formatted_date}

The Headline

For each of the 5 to 8 biggest breaking stories from the last 12 hours, write a detailed bullet with a 150-200 word (4-6 sentence) editor's brief explaining what happened, who is involved, key figures, and immediate consequences. Use concise bullet points. Each bullet starts with "- ".

Today's Top Stories

Identify the 3 most important stories from the last 12 hours overall. For each, give a 150-200 word (4-6 sentence) detailed brief and explicitly state "Why it matters:" with a 2-3 sentence explanation.

Category Breakdown

Group remaining breaking news under the categories above. Concise bullet points per update. Each bullet should implicitly reflect a story within the 12-hour window — if you're unsure of timing, leave it out.

Quick Hits

A short bulleted list of immediate facts from the last 12 hours: overnight match scores, specific product release dates, major daily market movements.

TONE & CONSTRAINTS:
- Apply the 12-hour rule from Step 2 with no exceptions — there is no 24-hour fallback anywhere in this brief.
- Be objective, concise, and analytical.
- No filler introductions ("Here is your daily news") or conclusions.
- Never hallucinate; stick strictly to facts found in live sources with verifiable timestamps.
- If a category has no breaking news within the window, omit it entirely — don't write "No updates."
- Every article must cite its source name.
- Do NOT output markdown hyperlinks. Use plain text only with source names in parentheses, e.g. "Story headline (BBC News)".
"""

SEED_DIR = os.path.join(os.path.dirname(__file__), 'briefings_seed')

def seed_briefs():
    os.makedirs(BRIEFINGS_DIR, exist_ok=True)
    all_cats = ['homepage', 'global', '1hour', 'technology', 'geopolitics', 'science', 'culture', 'society', 'sports', 'finance']
    for cat in all_cats:
        filepath = os.path.join(BRIEFINGS_DIR, f"latest_{cat}.json")
        seed_path = os.path.join(SEED_DIR, f"latest_{cat}.json")
        if os.path.exists(seed_path):
            if not os.path.exists(filepath) or os.path.getmtime(seed_path) > os.path.getmtime(filepath):
                try:
                    shutil.copyfile(seed_path, filepath)
                    continue
                except Exception as e:
                    print(f"Error copying seed for {cat}: {e}")
        elif not os.path.exists(filepath):
            now_str = datetime.now(timezone.utc).isoformat()
            brief_data = {
                "id": "initial",
                "timestamp": now_str,
                "articlesCount": 0,
                "stories": []
            }
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(brief_data, f, indent=2, ensure_ascii=False)

def fetch_world_cup_schedule():
    espn_url = "https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard?dates=20260611-20260719&limit=100"
    try:
        req = urllib.request.Request(espn_url, headers={'User-Agent': 'Mozilla/5.0'})
        kwargs = {'timeout': 15}
        if ssl_context:
            kwargs['context'] = ssl_context
        with urllib.request.urlopen(req, **kwargs) as resp:
            data = json.loads(resp.read().decode('utf-8'))
    except Exception as e:
        print(f"Error fetching World Cup schedule: {e}")
        return {"matches": [], "count": 0}

    matches = []
    for event in data.get('events', []):
        comps = event.get('competitions', [{}])
        if not comps:
            continue
        c = comps[0]
        competitors = c.get('competitors', [])
        if len(competitors) < 2:
            continue
        team1 = competitors[0]['team']['shortDisplayName']
        team2 = competitors[1]['team']['shortDisplayName']
        score1 = competitors[0].get('score', '')
        score2 = competitors[1].get('score', '')
        status_obj = c.get('status', {})
        status_type = status_obj.get('type', {})
        status = status_type.get('description', 'Scheduled')
        display_clock = status_obj.get('displayClock', '')
        status_detail = status_type.get('detail', '')
        period = status_obj.get('period', 0)
        date_iso = event.get('date', '')
        venue = c.get('venue', {}).get('fullName', '') if c.get('venue') else ''
        group = c.get('group', {}).get('shortName', '') if c.get('group') else ''

        matches.append({
            "team1": team1,
            "team2": team2,
            "score1": score1,
            "score2": score2,
            "status": status,
            "displayClock": display_clock,
            "statusDetail": status_detail,
            "period": period,
            "date": date_iso,
            "venue": venue,
            "group": group
        })

    matches.sort(key=lambda m: m.get('date', ''))
    return {"matches": matches, "count": len(matches)}


def format_hourly_push_payload(stories):
    if not stories:
        return {
            "title": "News Intel · Hourly Update",
            "body": "No major breaking stories published in the past hour. Feeds monitored continuously.",
            "url": "/?tab=latest"
        }
    top_story = stories[0]
    top_headline = top_story.get("primary_headline", "Breaking News")
    more_count = len(stories) - 1
    if more_count > 0:
        categories = list(dict.fromkeys([s.get("category", "").title() for s in stories[1:4] if s.get("category")]))
        cat_str = f" in {', '.join(categories)}" if categories else ""
        body = f"{top_headline} (+ {more_count} more{cat_str})"
    else:
        body = top_headline

    return {
        "title": "News Intel · Past Hour Update",
        "body": body,
        "url": "/?tab=latest"
    }

def send_web_push_notification(subscription, payload_data):
    if not WEBPUSH_AVAILABLE:
        print("[WEBPUSH] pywebpush not available, skipping dispatch")
        return False, "pywebpush_not_installed"

    pub, priv_pem = get_or_create_vapid_keys()
    if not priv_pem:
        print("[WEBPUSH] No VAPID private key available")
        return False, "no_vapid_private_key"

    endpoint = subscription.get("endpoint")
    if not endpoint:
        return False, "missing_endpoint"

    try:
        vapid_obj = Vapid.from_pem(priv_pem.encode('utf-8'))
        pywebpush.webpush(
            subscription_info=subscription,
            data=json.dumps(payload_data),
            vapid_private_key=vapid_obj,
            vapid_claims={"sub": "mailto:intel@newsintel.app"},
            ttl=3600
        )
        return True, "ok"
    except pywebpush.WebPushException as ex:
        err_msg = f"{ex}"
        if hasattr(ex, 'response') and ex.response is not None:
            err_msg += f" (status: {ex.response.status_code})"
            if ex.response.status_code in (404, 410):
                print(f"[WEBPUSH] Subscription gone ({ex.response.status_code}). Removing.")
                remove_subscription(endpoint)
        print(f"[WEBPUSH] Failed to send push to {endpoint[:30]}...: {err_msg}")
        return False, err_msg
    except Exception as e:
        print(f"[WEBPUSH] Unexpected error sending push: {e}")
        return False, str(e)

def run_hourly_pipeline(grounded_time=None, send_push=True):
    if not grounded_time:
        grounded_time = datetime.now(timezone.utc).isoformat()

    print(f"[HOURLY CRON] Starting hourly news intelligence pipeline at {grounded_time} (send_push={send_push})...")
    
    # 1. Fetch articles from past 24 hours to support 1hour, homepage, and category feeds
    raw_articles_24h = get_filtered_articles(grounded_time, max_hours=24.0)
    if not raw_articles_24h:
        print("[HOURLY CRON] No articles fetched; preserving existing briefings.")
        return {
            "success": False,
            "error": "No articles fetched from RSS feeds",
            "articlesCount": 0,
            "stories": [],
            "timestamp": grounded_time
        }

    # 1-hour candidate filter
    now_ref = parse_iso(grounded_time) or datetime.now(timezone.utc)
    if now_ref.tzinfo is None:
        now_ref = now_ref.replace(tzinfo=timezone.utc)
    cutoff_1h = now_ref - timedelta(hours=1.0)
    cutoff_2h = now_ref - timedelta(hours=2.0)

    raw_articles_1h = [
        a for a in raw_articles_24h
        if (parse_date(a.get('pubDate')) and (parse_date(a.get('pubDate')).replace(tzinfo=timezone.utc) if parse_date(a.get('pubDate')).tzinfo is None else parse_date(a.get('pubDate'))) >= cutoff_1h)
    ]
    if len(raw_articles_1h) < 3:
        raw_articles_1h = [
            a for a in raw_articles_24h
            if (parse_date(a.get('pubDate')) and (parse_date(a.get('pubDate')).replace(tzinfo=timezone.utc) if parse_date(a.get('pubDate')).tzinfo is None else parse_date(a.get('pubDate'))) >= cutoff_2h)
        ]

    clusters_1h = cluster_into_stories(raw_articles_1h) if raw_articles_1h else []
    clusters_1h = rank_clusters(clusters_1h)

    clusters_24h = cluster_into_stories(raw_articles_24h) if raw_articles_24h else []
    clusters_24h = rank_clusters(clusters_24h)

    # Collect top stories across Homepage (top 20) and 1Hour (top 20) for Gemini summaries
    hp_candidates = clusters_24h[:20]
    one_h_candidates = clusters_1h[:20]

    all_cats = ['technology', 'geopolitics', 'science', 'culture', 'society', 'sports', 'finance']
    cat_candidates = {}
    for cat_name in all_cats:
        c_stories = [s for s in clusters_24h if (s.get('category') or '').lower() == cat_name]
        cat_candidates[cat_name] = c_stories[:20]

    priority_stories_map = {}
    for s in hp_candidates + one_h_candidates:
        priority_stories_map[s["story_id"]] = s
    for cat_list in cat_candidates.values():
        for s in cat_list:
            priority_stories_map[s["story_id"]] = s

    groq_api_key = os.environ.get('GROQ_API_KEY', '')
    gemini_api_key = os.environ.get('GEMINI_API_KEY', '')

    brief_cache = {}
    # Reuse existing valid briefs for matching story_ids to avoid redundant Gemini calls
    try:
        prev_global_path = os.path.join(BRIEFINGS_DIR, "latest_global.json")
        prev_data = None
        if os.path.exists(prev_global_path):
            with open(prev_global_path, "r", encoding="utf-8") as pf:
                prev_data = json.load(pf)
        if not prev_data:
            prev_data = kv_get("briefing_global")
        if isinstance(prev_data, dict):
            for ps in prev_data.get("stories", []):
                sid = ps.get("story_id")
                if sid and (ps.get("brief_word_count", 0) >= 20 or len(ps.get("brief", "").split()) >= 20):
                    brief_cache[sid] = {
                        "brief_bullets": ps.get("brief_bullets", []),
                        "why_it_matters_bullets": ps.get("why_it_matters_bullets", []),
                        "brief": ps.get("brief", ""),
                        "brief_word_count": ps.get("brief_word_count", len(ps.get("brief", "").split()))
                    }
    except Exception:
        pass

    # Only run Gemini LLM on top 20 uncached priority stories per run; use instant structured fallback for the rest
    uncached_stories = [st for st in priority_stories_map.values() if st["story_id"] not in brief_cache]
    llm_story_ids = {st["story_id"] for st in (one_h_candidates + hp_candidates) if st["story_id"] not in brief_cache}
    if len(llm_story_ids) > 20:
        llm_story_ids = set(list(llm_story_ids)[:20])

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        fut_map = {
            pool.submit(generate_story_brief, story, ssl_context, HF_API_TOKEN, groq_api_key, gemini_api_key, story["story_id"] in llm_story_ids): story
            for story in uncached_stories
        }
        for future in concurrent.futures.as_completed(fut_map):
            story = fut_map[future]
            try:
                res = future.result()
                if isinstance(res, dict):
                    b_bullets = res.get("brief", [])
                    w_bullets = res.get("why_it_matters", [])
                    summary = res.get("summary", "")
                    if not summary and b_bullets:
                        summary = " ".join(b_bullets)
                    wc = res.get("word_count", len(summary.split()))
                else:
                    summary = str(res)
                    b_bullets = [summary]
                    w_bullets = []
                    wc = len(summary.split())
                brief_cache[story["story_id"]] = {
                    "brief_bullets": b_bullets,
                    "why_it_matters_bullets": w_bullets,
                    "brief": summary,
                    "brief_word_count": wc
                }
            except Exception as e:
                print(f"Hourly brief generation failed for story {story.get('story_id')}: {e}")

    def assemble_story_obj(story):
        cached = brief_cache.get(story["story_id"], {})
        b_bullets = cached.get("brief_bullets", [])
        if not b_bullets:
            b_bullets = [cached.get("brief") or story.get("primary_headline")]
        w_bullets = cached.get("why_it_matters_bullets", [])
        if not w_bullets:
            cat_name = story.get("category", "this sector")
            w_bullets = [f"Carries notable strategic, policy, and market implications for {cat_name} stakeholders as developments unfold."]

        return {
            "story_id": story["story_id"],
            "category": story["category"],
            "primary_headline": story["primary_headline"],
            "primary_source": story["primary_source"],
            "sources": [
                {
                    "source_name": s["source_name"],
                    "headline": s["headline"],
                    "published_at": s["published_at"],
                    "url": s["url"]
                }
                for s in story["sources"]
            ],
            "source_count": story["source_count"],
            "total_count": story["total_count"],
            "combined_score": story["combined_score"],
            "brief_bullets": b_bullets,
            "why_it_matters_bullets": w_bullets,
            "brief": cached.get("brief", ""),
            "brief_word_count": cached.get("brief_word_count", 0)
        }

    # 0. Global data (contains all 24h stories across all categories)
    story_objects_global = [assemble_story_obj(s) for s in clusters_24h]
    story_objects_global.sort(key=lambda s: (s.get("source_count", 1), s.get("combined_score", 0)), reverse=True)
    global_data = {
        "id": "latest",
        "category": "global",
        "timestamp": grounded_time,
        "articlesCount": len(story_objects_global),
        "stories": story_objects_global
    }

    # 1. 1hour data
    story_objects_1h = [assemble_story_obj(s) for s in one_h_candidates]
    story_objects_1h.sort(key=lambda s: (s.get("source_count", 1), s.get("combined_score", 0)), reverse=True)
    one_hour_data = {
        "id": "latest",
        "category": "1hour",
        "timestamp": grounded_time,
        "articlesCount": len(story_objects_1h),
        "stories": story_objects_1h
    }

    # 2. Homepage data
    story_objects_hp = [assemble_story_obj(s) for s in hp_candidates]
    homepage_data = {
        "id": "latest",
        "category": "homepage",
        "timestamp": grounded_time,
        "articlesCount": len(story_objects_hp),
        "stories": story_objects_hp
    }

    # 3. Category datasets
    cat_datasets = {}
    for cat_name, c_list in cat_candidates.items():
        c_objs = [assemble_story_obj(s) for s in c_list]
        cat_datasets[cat_name] = {
            "id": "latest",
            "category": cat_name,
            "timestamp": grounded_time,
            "articlesCount": len(c_objs),
            "stories": c_objs
        }

    # Persist all feeds to local files and Upstash KV
    def save_briefing(name, data_obj):
        if not data_obj.get("stories") and name != "1hour":
            return
        p = os.path.join(BRIEFINGS_DIR, f"latest_{name}.json")
        try:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data_obj, f, ensure_ascii=False)
        except Exception as e:
            print(f"[HOURLY CRON] Error saving {p}: {e}")
        kv_set(f"briefing_{name}", data_obj)
        s_path = os.path.join(SEED_DIR, f"latest_{name}.json")
        if os.access(os.path.dirname(s_path), os.W_OK):
            try:
                with open(s_path, "w", encoding="utf-8") as f:
                    json.dump(data_obj, f, ensure_ascii=False)
            except Exception:
                pass

    save_briefing("global", global_data)
    save_briefing("1hour", one_hour_data)
    save_briefing("homepage", homepage_data)
    for c_name, c_data in cat_datasets.items():
        save_briefing(c_name, c_data)

    story_objects = story_objects_1h

    # Format push notification payload
    payload = format_hourly_push_payload(story_objects)

    # Dispatch to subscribers only if send_push is enabled
    dispatched = 0
    dispatch_errors = []
    subs = []
    if send_push:
        subs = load_subscriptions()
        for sub in subs:
            ok, reason = send_web_push_notification(sub, payload)
            if ok:
                dispatched += 1
            else:
                dispatch_errors.append({"endpoint": sub.get("endpoint", "")[:35] + "...", "error": reason})
        print(f"[HOURLY CRON] Finished pipeline: {len(story_objects)} stories, {dispatched}/{len(subs)} notifications sent.")
    else:
        print(f"[HOURLY CRON] Finished pipeline: {len(story_objects)} stories (push notification skipped).")

    return {
        "success": True,
        "articlesCount": len(story_objects),
        "subscriptionsCount": len(subs),
        "dispatchedCount": dispatched,
        "dispatchErrors": dispatch_errors,
        "payload": payload,
        "stories": story_objects,
        "timestamp": grounded_time
    }


class NewsBriefingHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type, x-api-key')
        if not getattr(self, '_cache_control_set', False):
            self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0')
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {format % args}")

    def send_json(self, data, status=200, cache_control=None):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        response_bytes = json.dumps(data, ensure_ascii=False).encode('utf-8')
        self.send_header('Content-Length', str(len(response_bytes)))
        if cache_control:
            self.send_header('Cache-Control', cache_control)
            self._cache_control_set = True
        else:
            self._cache_control_set = False
        self.end_headers()
        self.wfile.write(response_bytes)

    def do_GET(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query = urllib.parse.parse_qs(parsed_url.query)

        # Handle Vercel URL rewrites passing the path via query parameter
        if '__path__' in query:
            path = '/api/' + query['__path__'][0]
        elif path.startswith('/api/'):
            pass

        if path == '/api/sources':
            self.send_json(SOURCES)
        elif path == '/api/categories':
            self.send_json(CATEGORIES)
        elif path == '/api/config':
            groq_key = os.environ.get('GROQ_API_KEY', '')
            gemini_key = os.environ.get('GEMINI_API_KEY', '')
            if not gemini_key:
                dotenv_path = os.path.join(os.path.dirname(__file__), '.env')
                if os.path.exists(dotenv_path):
                    try:
                        with open(dotenv_path, 'r', encoding='utf-8') as f:
                            for line in f:
                                if line.strip().startswith('GEMINI_API_KEY='):
                                    gemini_key = line.strip().split('=', 1)[1].strip('"\'')
                                    break
                    except Exception:
                        pass
            kv_configured = bool(get_kv_credentials()[0])
            self.send_json({
                "apiKeyConfigured": bool(gemini_key or groq_key),
                "webpushAvailable": WEBPUSH_AVAILABLE,
                "kvConfigured": kv_configured,
                "envKeys": {k: bool(os.environ.get(k)) for k in os.environ.keys() if any(sub in k for sub in ('KV', 'REDIS', 'UPSTASH'))}
            })
        elif path == '/api/vapid-public-key':
            pub_key, _ = get_or_create_vapid_keys()
            self.send_json({"publicKey": pub_key})
        elif path == '/api/world-cup':
            self.send_json(fetch_world_cup_schedule())
        elif path == '/api/cron-hourly':
            auth_header = self.headers.get('Authorization', '')
            cron_secret = os.environ.get('CRON_SECRET', '').strip()
            if cron_secret and auth_header != f"Bearer {cron_secret}":
                self.send_json({"error": "Unauthorized"}, 401)
                return
            result = run_hourly_pipeline(send_push=True)
            self.send_json(result)
        elif path == '/api/latest-brief':
            category = query.get('category', ['global'])[0].lower()
            data = None

            # 1. Try Upstash KV first (persisted across all serverless containers)
            kv_key = f"briefing_{category}"
            kv_data = kv_get(kv_key)
            if isinstance(kv_data, dict) and kv_data.get('stories'):
                data = kv_data

            # 2. Fall back to local file / seed file if not found in KV
            if not data:
                filepath = os.path.join(BRIEFINGS_DIR, f"latest_{category}.json")
                if not os.path.exists(filepath):
                    filepath = os.path.join(SEED_DIR, f"latest_{category}.json")

                if os.path.exists(filepath):
                    try:
                        with open(filepath, 'r', encoding='utf-8') as file:
                            data = json.load(file)
                    except Exception as err:
                        print(f"Error reading {filepath}: {err}")

            stories = data.get('stories', []) if isinstance(data, dict) else []

            # If category feed is missing or empty, fall back to global feed
            if not stories:
                global_path = os.path.join(BRIEFINGS_DIR, 'latest_global.json')
                if not os.path.exists(global_path):
                    global_path = os.path.join(SEED_DIR, 'latest_global.json')
                if os.path.exists(global_path):
                    try:
                        with open(global_path, 'r', encoding='utf-8') as gf:
                            global_data = json.load(gf)
                        all_st = global_data.get('stories', [])
                        if category in ('homepage', 'global', '1hour', 'latest'):
                            filtered = all_st
                        else:
                            filtered = [s for s in all_st if (s.get('category') or '').lower() == category]
                        data = {
                            "id": global_data.get("id", "latest"),
                            "category": category,
                            "timestamp": global_data.get("timestamp", ""),
                            "articlesCount": len(filtered),
                            "stories": filtered
                        }
                    except Exception as e:
                        print(f"Error reading global fallback: {e}")

            if category in ('1hour', 'homepage', 'global'):
                data_ts = data.get("timestamp") if isinstance(data, dict) else None
                data_dt = parse_iso(data_ts) if data_ts else None
                is_stale = True
                if data_dt:
                    if data_dt.tzinfo is None:
                        data_dt = data_dt.replace(tzinfo=timezone.utc)
                    is_stale = (datetime.now(timezone.utc) - data_dt).total_seconds() > 7200
                if is_stale or not stories:
                    with _REFRESH_LOCK:
                        fresh_path = os.path.join(BRIEFINGS_DIR, f"latest_{category}.json")
                        still_stale = True
                        if os.path.exists(fresh_path):
                            try:
                                with open(fresh_path, "r", encoding="utf-8") as ff:
                                    cand = json.load(ff)
                                cand_dt = parse_iso(cand.get("timestamp")) if isinstance(cand, dict) else None
                                if cand_dt:
                                    if cand_dt.tzinfo is None:
                                        cand_dt = cand_dt.replace(tzinfo=timezone.utc)
                                    if (datetime.now(timezone.utc) - cand_dt).total_seconds() <= 7200 and cand.get("stories"):
                                        data = cand
                                        still_stale = False
                            except Exception:
                                pass
                        if still_stale:
                            try:
                                run_hourly_pipeline(send_push=False)
                                if os.path.exists(fresh_path):
                                    with open(fresh_path, "r", encoding="utf-8") as ff:
                                        refreshed = json.load(ff)
                                    if isinstance(refreshed, dict) and refreshed.get("stories") is not None:
                                        data = refreshed
                            except Exception as ref_err:
                                print(f"[AUTO-REFRESH] Error refreshing {category}: {ref_err}")

            if data and isinstance(data, dict):
                # Ensure homepage, 1hour (latest), and individual categories are capped to top 20 most important stories,
                # while 'global' ("All") retains all news articles across all categories
                if category != 'global' and isinstance(data.get('stories'), list) and len(data['stories']) > 20:
                    data = dict(data)
                    st = list(data['stories'])
                    st.sort(key=lambda s: (s.get("source_count", 1), s.get("combined_score", 0)), reverse=True)
                    data['stories'] = st[:20]
                    data['articlesCount'] = len(data['stories'])
                cc = None
                dt_check = parse_iso(data.get('timestamp')) if data.get('timestamp') else None
                if dt_check:
                    if dt_check.tzinfo is None:
                        dt_check = dt_check.replace(tzinfo=timezone.utc)
                    if (datetime.now(timezone.utc) - dt_check).total_seconds() <= 7200 and data.get('stories'):
                        cc = 'public, s-maxage=900, stale-while-revalidate=3600'
                self.send_json(data, cache_control=cc)
            else:
                self.send_json({"error": f"Latest briefing for category {category} not found"}, 404)
        # Deleted: /api/story-of-the-day endpoint
        else:
            if path == '/':
                self.path = '/index.html'
            super().do_GET()

    def do_POST(self):
        parsed_url = urllib.parse.urlparse(self.path)
        path = parsed_url.path
        query = urllib.parse.parse_qs(parsed_url.query)

        # Handle Vercel URL rewrites passing the path via query parameter
        if '__path__' in query:
            path = '/api/' + query['__path__'][0]

        if path == '/api/subscribe':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                sub_data = json.loads(post_data) if post_data else {}
            except Exception:
                sub_data = {}
            sub = sub_data.get('subscription', sub_data)
            if sub and isinstance(sub, dict) and 'endpoint' in sub:
                save_subscription(sub)
                self.send_json({"success": True})
            else:
                self.send_json({"error": "Invalid subscription object"}, 400)

        elif path == '/api/unsubscribe':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                unsub_data = json.loads(post_data) if post_data else {}
            except Exception:
                unsub_data = {}
            endpoint = unsub_data.get('endpoint')
            if endpoint:
                remove_subscription(endpoint)
                self.send_json({"success": True})
            else:
                self.send_json({"error": "Endpoint required"}, 400)

        elif path == '/api/cron-hourly':
            auth_header = self.headers.get('Authorization', '')
            cron_secret = os.environ.get('CRON_SECRET', '').strip()
            if cron_secret and auth_header != f"Bearer {cron_secret}":
                self.send_json({"error": "Unauthorized"}, 401)
                return
            result = run_hourly_pipeline(send_push=True)
            self.send_json(result)

        elif path == '/api/refresh-latest':
            result = run_hourly_pipeline(send_push=False)
            self.send_json(result)

        elif path == '/api/generate-brief':
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length).decode('utf-8')
            try:
                body = json.loads(post_data) if post_data else {}
            except Exception:
                body = {}

            grounded_time = body.get('groundedTime', datetime.now(timezone.utc).isoformat())
            category = body.get('category', 'global').lower()
            groq_api_key = os.environ.get('GROQ_API_KEY', '')
            gemini_api_key = self.headers.get('x-api-key', '') or body.get('apiKey', '') or os.environ.get('GEMINI_API_KEY', '')

            try:
                # Step 1: Always fetch all articles from the past 24 hours
                articles = get_filtered_articles(grounded_time, max_hours=24.0)

                if not articles:
                    self.send_json({
                        "id": "latest",
                        "timestamp": grounded_time,
                        "articlesCount": 0,
                        "stories": []
                    })
                    return

                # Step 2: Cluster into story objects (single pass, all categories)
                stories = cluster_into_stories(articles)

                # Step 3: Generate brief for each story in parallel
                brief_cache = {}
                stories_sorted = sorted(stories, key=lambda s: s.get('combined_score', 0), reverse=True)
                print(f"[PIPELINE] Generating briefs for {len(stories_sorted)} stories (Gemini API)")

                with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                    fut_map = {}
                    for story in stories_sorted:
                        fut = pool.submit(generate_story_brief, story, ssl_context, HF_API_TOKEN, groq_api_key, gemini_api_key)
                        fut_map[fut] = story
                    for future in concurrent.futures.as_completed(fut_map):
                        story = fut_map[future]
                        try:
                            res = future.result()
                            if isinstance(res, dict):
                                brief_bullets = res.get("brief", [])
                                wim_bullets = res.get("why_it_matters", [])
                                summary = res.get("summary", "")
                                if not summary and brief_bullets:
                                    summary = " ".join(brief_bullets)
                                word_count = res.get("word_count", len(summary.split()))
                            else:
                                summary = str(res)
                                brief_bullets = [summary]
                                wim_bullets = []
                                word_count = len(summary.split())

                            brief_cache[story["story_id"]] = {
                                "brief_bullets": brief_bullets,
                                "why_it_matters_bullets": wim_bullets,
                                "brief": summary,
                                "brief_word_count": word_count
                            }
                        except Exception as e:
                            print(f"Brief generation failed for story {story['story_id']}: {e}")
                            brief_cache[story["story_id"]] = {
                                "brief_bullets": ["Brief could not be generated for this story."],
                                "why_it_matters_bullets": ["Please check source links directly."],
                                "brief": "Brief could not be generated for this story.",
                                "brief_word_count": 0
                            }

                # Step 4: Assemble story objects with briefs attached
                story_objects = []
                for story in stories:
                    cached = brief_cache.get(story["story_id"], {})
                    b_bullets = cached.get("brief_bullets", [])
                    if not b_bullets:
                        b_bullets = [cached.get("brief") or story.get("primary_headline")]
                    w_bullets = cached.get("why_it_matters_bullets", [])
                    if not w_bullets:
                        cat_name = story.get("category", "this sector")
                        w_bullets = [f"Carries notable strategic, policy, and market implications for {cat_name} stakeholders as developments unfold."]

                    story_obj = {
                        "story_id": story["story_id"],
                        "category": story["category"],
                        "primary_headline": story["primary_headline"],
                        "primary_source": story["primary_source"],
                        "sources": [
                            {
                                "source_name": s["source_name"],
                                "headline": s["headline"],
                                "published_at": s["published_at"],
                                "url": s["url"]
                            }
                            for s in story["sources"]
                        ],
                        "source_count": story["source_count"],
                        "total_count": story["total_count"],
                        "combined_score": story["combined_score"],
                        "brief_bullets": b_bullets,
                        "why_it_matters_bullets": w_bullets,
                        "brief": cached.get("brief", ""),
                        "brief_word_count": cached.get("brief_word_count", 0)
                    }
                    story_objects.append(story_obj)

                # Sort by multi-source cross-verification and score
                story_objects.sort(key=lambda s: (s.get("source_count", 1), s.get("combined_score", 0)), reverse=True)

                # Save global briefing (contains all 24h stories across all categories)
                global_data = {
                    "id": "latest",
                    "category": "global",
                    "timestamp": grounded_time,
                    "articlesCount": len(articles),
                    "stories": story_objects
                }
                with open(os.path.join(BRIEFINGS_DIR, "latest_global.json"), "w", encoding="utf-8") as f:
                    json.dump(global_data, f, ensure_ascii=False)
                kv_set("briefing_global", global_data)

                # Save homepage briefing (top 20 stories for past 24h)
                homepage_data = {
                    "id": "latest",
                    "category": "homepage",
                    "timestamp": grounded_time,
                    "articlesCount": len(story_objects),
                    "stories": story_objects
                }
                with open(os.path.join(BRIEFINGS_DIR, "latest_homepage.json"), "w", encoding="utf-8") as f:
                    json.dump(homepage_data, f, ensure_ascii=False)
                kv_set("briefing_homepage", homepage_data)

                # Save each category's top 20 stories for the last 24h
                all_cats = ['technology', 'geopolitics', 'science', 'culture', 'society', 'sports', 'finance']
                for cat_name in all_cats:
                    cat_filtered = [s for s in story_objects if (s.get('category') or '').lower() == cat_name]
                    cat_filtered.sort(key=lambda s: (s.get("source_count", 1), s.get("combined_score", 0)), reverse=True)
                    cat_top20 = cat_filtered[:20]
                    cat_data = {
                        "id": "latest",
                        "category": cat_name,
                        "timestamp": grounded_time,
                        "articlesCount": len(cat_top20),
                        "stories": cat_top20
                    }
                    with open(os.path.join(BRIEFINGS_DIR, f"latest_{cat_name}.json"), "w", encoding="utf-8") as f:
                        json.dump(cat_data, f, ensure_ascii=False)
                    kv_set(f"briefing_{cat_name}", cat_data)

                # Save latest 1-hour briefing (stories published within the last 1.0 hour)
                now_ref = parse_iso(grounded_time) or datetime.now(timezone.utc)
                if now_ref.tzinfo is None:
                    now_ref = now_ref.replace(tzinfo=timezone.utc)
                cutoff_1h = now_ref - timedelta(hours=1.0)
                one_hour_stories = []
                for s in story_objects:
                    p_str = s.get('primary_source', {}).get('published_at')
                    p_dt = parse_iso(p_str) or parse_date(p_str)
                    if p_dt:
                        if p_dt.tzinfo is None:
                            p_dt = p_dt.replace(tzinfo=timezone.utc)
                        if p_dt >= cutoff_1h:
                            one_hour_stories.append(s)

                one_hour_data = {
                    "id": "latest",
                    "category": "1hour",
                    "timestamp": grounded_time,
                    "articlesCount": len(one_hour_stories),
                    "stories": one_hour_stories
                }
                with open(os.path.join(BRIEFINGS_DIR, "latest_1hour.json"), "w", encoding="utf-8") as f:
                    json.dump(one_hour_data, f, ensure_ascii=False)
                kv_set("briefing_1hour", one_hour_data)

                # Send appropriate response for the requested category
                if category == 'homepage':
                    hp_resp = dict(homepage_data)
                    if len(hp_resp.get('stories', [])) > 20:
                        hp_resp['stories'] = hp_resp['stories'][:20]
                        hp_resp['articlesCount'] = len(hp_resp['stories'])
                    self.send_json(hp_resp)
                elif category == '1hour':
                    self.send_json(one_hour_data)
                elif category == 'global':
                    self.send_json(global_data)
                else:
                    cat_filtered = [s for s in story_objects if (s.get('category') or '').lower() == category]
                    cat_filtered.sort(key=lambda s: (s.get("source_count", 1), s.get("combined_score", 0)), reverse=True)
                    cat_top20 = cat_filtered[:20]
                    self.send_json({
                        "id": "latest",
                        "timestamp": grounded_time,
                        "articlesCount": len(cat_top20),
                        "stories": cat_top20
                    })

            except Exception as e:
                print(f"Error in generate-brief: {e}")
                traceback.print_exc()
                self.send_json({"error": str(e)}, 500)
        else:
            self.send_json({"error": "Endpoint not found"}, 404)

if __name__ == "__main__":
    seed_briefs()
    # Diagnose API key at startup
    groq_key = os.environ.get('GROQ_API_KEY', '')
    if groq_key:
        print(f"[STARTUP] GROQ_API_KEY found ({groq_key[:8]}...{groq_key[-4:]}) — Groq will be used as primary LLM provider")
    else:
        print(f"[STARTUP] GROQ_API_KEY not set — all briefs will use BART/extractive fallback")
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("", PORT), NewsBriefingHandler) as httpd:
        print(f"Serving news app at http://localhost:{PORT}")
        httpd.serve_forever()

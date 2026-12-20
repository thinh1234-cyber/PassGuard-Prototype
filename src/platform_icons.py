"""Offline icon registry for Group glyphs and Platform brand SVGs."""

from __future__ import annotations

from functools import lru_cache
import re
from urllib.parse import urlparse


GROUP_GLYPH_KEYS: tuple[str, ...] = (
    "folder",
    "bank",
    "card",
    "wallet",
    "id_card",
    "shield",
    "landmark",
    "briefcase",
    "code",
    "terminal",
    "cloud",
    "server",
    "database",
    "key",
    "mail",
    "chat",
    "globe",
    "users",
    "phone",
    "home",
    "bag",
    "music",
    "play",
    "gamepad",
    "camera",
    "book",
    "star",
    "grad_cap",
)

GROUP_COLOR_SWATCHES: tuple[str, ...] = (
    "#0F766E",  # Mineral Teal
    "#1D4ED8",  # Cobalt
    "#15803D",  # Forest Sage
    "#4338CA",  # Slate Indigo
    "#B45309",  # Amber Ochre
    "#BE123C",  # Deep Rose
    "#334155",  # Slate Steel
    "#52525B",  # Graphite
)


# Ordered longest/most-specific aliases first within categories.
_DOMAIN_RULES: tuple[tuple[str, str], ...] = (
    # Google & Microsoft & Apple
    ("mail.google.com", "gmail"),
    ("drive.google.com", "google_drive"),
    ("gemini.google.com", "gemini"),
    ("youtube.com", "youtube"),
    ("youtu.be", "youtube"),
    ("google.", "google"),
    ("outlook.", "outlook"),
    ("onedrive.", "onedrive"),
    ("teams.microsoft.com", "teams"),
    ("azure.microsoft.com", "azure"),
    ("microsoft.", "microsoft"),
    ("live.com", "outlook"),
    ("hotmail.com", "outlook"),
    ("icloud.com", "icloud"),
    ("apple.com", "apple"),
    # Dev, Cloud, AI
    ("github.com", "github"),
    ("gitlab.com", "gitlab"),
    ("stackoverflow.com", "stackoverflow"),
    ("huggingface.co", "huggingface"),
    ("npmjs.com", "npm"),
    ("pypi.org", "pypi"),
    ("vercel.com", "vercel"),
    ("netlify.com", "netlify"),
    ("cloudflare.com", "cloudflare"),
    ("docker.com", "docker"),
    ("aws.amazon.com", "aws"),
    ("amazon.", "amazon"),
    ("chatgpt.com", "openai"),
    ("openai.com", "openai"),
    ("claude.ai", "claude"),
    ("anthropic.com", "claude"),
    ("replit.com", "replit"),
    ("linear.app", "linear"),
    ("atlassian.", "atlassian"),
    ("trello.com", "trello"),
    ("jira.", "jira"),
    ("oracle.com", "oracle"),
    # Social & Chat
    ("discord.com", "discord"),
    ("discord.gg", "discord"),
    ("messenger.com", "messenger"),
    ("facebook.com", "facebook"),
    ("fb.com", "facebook"),
    ("instagram.com", "instagram"),
    ("threads.net", "threads"),
    ("whatsapp.com", "whatsapp"),
    ("telegram.org", "telegram"),
    ("t.me", "telegram"),
    ("twitter.com", "x"),
    ("x.com", "x"),
    ("tiktok.com", "tiktok"),
    ("linkedin.com", "linkedin"),
    ("reddit.com", "reddit"),
    ("pinterest.com", "pinterest"),
    ("snapchat.com", "snapchat"),
    ("slack.com", "slack"),
    ("zoom.us", "zoom"),
    # Productivity & Media & Gaming
    ("notion.so", "notion"),
    ("figma.com", "figma"),
    ("canva.com", "canva"),
    ("dropbox.com", "dropbox"),
    ("mega.nz", "mega"),
    ("adobe.com", "adobe"),
    ("medium.com", "medium"),
    ("wordpress.", "wordpress"),
    ("shopify.com", "shopify"),
    ("ebay.com", "ebay"),
    ("zoho.com", "zoho"),
    ("steampowered.com", "steam"),
    ("epicgames.com", "epic"),
    ("riotgames.com", "riot"),
    ("playstation.com", "playstation"),
    ("xbox.com", "xbox"),
    ("twitch.tv", "twitch"),
    ("spotify.com", "spotify"),
    ("netflix.com", "netflix"),
    ("duolingo.com", "duolingo"),
    ("coursera.org", "coursera"),
    ("udemy.com", "udemy"),
    ("airbnb.", "airbnb"),
    ("booking.com", "booking"),
    # Global Finance & Security
    ("paypal.com", "paypal"),
    ("stripe.com", "stripe"),
    ("wise.com", "wise"),
    ("binance.com", "binance"),
    ("coinbase.com", "coinbase"),
    ("proton.me", "proton"),
    ("protonmail.com", "proton"),
    ("bitwarden.com", "bitwarden"),
    # Vietnamese Public Services & Gov
    ("vneid.gov.vn", "vneid"),
    ("dichvucong.gov.vn", "dichvucong"),
    ("dichvucong.hochiminhcity.gov.vn", "congdichvucong_hcm"),
    ("dichvucong.hanoi.gov.vn", "congdichvucong_hn"),
    ("baohiemxahoi.gov.vn", "bhxh"),
    ("vssid", "vssid"),
    ("thuedientu.gdt.gov.vn", "thuedientu"),
    ("etax", "etax"),
    ("hochieu", "hochieu"),
    ("gplx.gov.vn", "gplx"),
    ("vpostcode.vn", "vpostcode"),
    ("vnpost.vn", "vnpost"),
    ("csgt.vn", "csgt"),
    ("dancuquocgia.gov.vn", "dancu"),
    ("thisinh.thitotnghiepthpt.edu.vn", "thithpt"),
    ("cskh.evn", "evn"),
    ("evn.com.vn", "evn"),
    ("sawaco.com.vn", "sawaco"),
    ("customs.gov.vn", "haiquan"),
    ("vbsp.org.vn", "nganhangchinhsach"),
    ("kbnn", "khobachanuoc"),
    ("chinhphu.vn", "chinhphu"),
    (".gov.vn", "vietnam_gov"),
    # Vietnamese Banks & Finance
    ("vietcombank.com.vn", "vietcombank"),
    ("techcombank.com", "techcombank"),
    ("mbbank.com.vn", "mbbank"),
    ("bidv.com.vn", "bidv"),
    ("agribank.com.vn", "agribank"),
    ("vietinbank.vn", "vietinbank"),
    ("acb.com.vn", "acb"),
    ("tpb.vn", "tpbank"),
    ("vpbank.com.vn", "vpbank"),
    ("sacombank.com.vn", "sacombank"),
    ("vib.com.vn", "vib"),
    ("hdbank.com.vn", "hdbank"),
    ("shb.com.vn", "shb"),
    ("ocb.com.vn", "ocb"),
    ("msb.com.vn", "msb"),
    ("seabank.com.vn", "seabank"),
    ("lpbank.com.vn", "lpbank"),
    ("eximbank.com.vn", "eximbank"),
    ("cake.vn", "cake"),
    ("timo.vn", "timo"),
    ("homecredit.vn", "homecredit"),
    ("fecredit.com.vn", "fecredit"),
    ("shinhan.com.vn", "shinhan"),
    ("hdsaison.com.vn", "hdsaison"),
    # Vietnamese E-wallets, Telcos, Commerce, Jobs, Mobility, Media
    ("momo.vn", "momo"),
    ("zalopay.vn", "zalopay"),
    ("zalo.me", "zalo"),
    ("vnpay.vn", "vnpay"),
    ("viettelmoney", "viettelmoney"),
    ("viettel.vn", "viettel"),
    ("vietteltelecom.vn", "viettel"),
    ("vinaphone.com.vn", "vinaphone"),
    ("vnpt.vn", "vnpt"),
    ("mobifone.vn", "mobifone"),
    ("fptplay.vn", "fptplay"),
    ("fpt.vn", "fpt"),
    ("fpt.com", "fpt"),
    ("shopeepay.vn", "shopeepay"),
    ("shopee.vn", "shopee"),
    ("lazada.vn", "lazada"),
    ("tiki.vn", "tiki"),
    ("sendo.vn", "sendo"),
    ("grab.com", "grab"),
    ("be.com.vn", "be"),
    ("xanhsm.com", "xanhsm"),
    ("topcv.vn", "topcv"),
    ("vietnamworks.com", "vietnamworks"),
    ("itviec.com", "itviec"),
    ("careerviet.vn", "careerviet"),
    ("vieon.vn", "vieon"),
    ("kplus.vn", "kplus"),
    ("cgv.vn", "cgv"),
    ("vietjetair.com", "vietjet"),
    ("vietnamairlines.com", "vnairlines"),
    ("traveloka.com", "traveloka"),
    ("agoda.com", "agoda"),
)


_TITLE_ALIASES: tuple[tuple[str, str], ...] = (
    # Vietnamese Public Services & Gov (check multi-word/specific first)
    ("dịch vụ công hcm", "congdichvucong_hcm"),
    ("dich vu cong hcm", "congdichvucong_hcm"),
    ("dvc hcm", "congdichvucong_hcm"),
    ("dịch vụ công hà nội", "congdichvucong_hn"),
    ("dich vu cong ha noi", "congdichvucong_hn"),
    ("dvc hà nội", "congdichvucong_hn"),
    ("dvc ha noi", "congdichvucong_hn"),
    ("dịch vụ công", "dichvucong"),
    ("dich vu cong", "dichvucong"),
    ("dvc quốc gia", "dichvucong"),
    ("dvcqg", "dichvucong"),
    ("chính phủ", "chinhphu"),
    ("chinh phu", "chinhphu"),
    ("vneid", "vneid"),
    ("vssid", "vssid"),
    ("bảo hiểm xã hội", "bhxh"),
    ("bao hiem xa hoi", "bhxh"),
    ("bhxh", "bhxh"),
    ("bảo hiểm y tế", "baohiem_yte"),
    ("bhyt", "baohiem_yte"),
    ("etax", "etax"),
    ("thuế điện tử", "thuedientu"),
    ("thue dien tu", "thuedientu"),
    ("hộ chiếu", "hochieu"),
    ("ho chieu", "hochieu"),
    ("passport vn", "hochieu"),
    ("giấy phép lái xe", "gplx"),
    ("gplx", "gplx"),
    ("vpostcode", "vpostcode"),
    ("vnpost", "vnpost"),
    ("bưu điện", "vnpost"),
    ("csgt", "csgt"),
    ("dân cư quốc gia", "dancu"),
    ("dan cu quoc gia", "dancu"),
    ("thi thpt", "thithpt"),
    ("tốt nghiệp thpt", "thithpt"),
    ("điện lực", "evn"),
    ("evn", "evn"),
    ("sawaco", "sawaco"),
    ("hải quan", "haiquan"),
    ("hai quan", "haiquan"),
    ("kho bạc", "khobachanuoc"),
    ("kbnn", "khobachanuoc"),
    ("ngân hàng chính sách", "nganhangchinhsach"),
    ("vbsp", "nganhangchinhsach"),
    ("đảng viên", "dangvien"),
    ("sổ tay đảng viên", "dangvien"),
    # Vietnamese Banks & Finance
    ("vietcombank", "vietcombank"),
    ("vcb", "vietcombank"),
    ("techcombank", "techcombank"),
    ("tcb", "techcombank"),
    ("mbbank", "mbbank"),
    ("mb bank", "mbbank"),
    ("bidv", "bidv"),
    ("agribank", "agribank"),
    ("vietinbank", "vietinbank"),
    ("acb", "acb"),
    ("tpbank", "tpbank"),
    ("vpbank", "vpbank"),
    ("sacombank", "sacombank"),
    ("vib", "vib"),
    ("hdbank", "hdbank"),
    ("shb", "shb"),
    ("ocb", "ocb"),
    ("msb", "msb"),
    ("seabank", "seabank"),
    ("lpbank", "lpbank"),
    ("eximbank", "eximbank"),
    ("cake by vpbank", "cake"),
    ("cake bank", "cake"),
    ("timo", "timo"),
    ("home credit", "homecredit"),
    ("homecredit", "homecredit"),
    ("fe credit", "fecredit"),
    ("fecredit", "fecredit"),
    ("shinhan", "shinhan"),
    ("hd saison", "hdsaison"),
    ("hdsaison", "hdsaison"),
    # Vietnamese E-wallets, Telcos, Commerce, Jobs, Mobility, Media
    ("viettel money", "viettelmoney"),
    ("viettelmoney", "viettelmoney"),
    ("viettel", "viettel"),
    ("vinaphone", "vinaphone"),
    ("vnpt", "vnpt"),
    ("mobifone", "mobifone"),
    ("fpt play", "fptplay"),
    ("fptplay", "fptplay"),
    ("fpt", "fpt"),
    ("momo", "momo"),
    ("zalopay", "zalopay"),
    ("zalo pay", "zalopay"),
    ("zalo", "zalo"),
    ("vnpay", "vnpay"),
    ("shopeepay", "shopeepay"),
    ("shopee pay", "shopeepay"),
    ("shopee", "shopee"),
    ("lazada", "lazada"),
    ("tiki", "tiki"),
    ("sendo", "sendo"),
    ("xanh sm", "xanhsm"),
    ("xanhsm", "xanhsm"),
    ("grab", "grab"),
    ("topcv", "topcv"),
    ("top cv", "topcv"),
    ("vietnamworks", "vietnamworks"),
    ("itviec", "itviec"),
    ("careerviet", "careerviet"),
    ("vieon", "vieon"),
    ("k+", "kplus"),
    ("kplus", "kplus"),
    ("cgv", "cgv"),
    ("vietjet", "vietjet"),
    ("vietnam airlines", "vnairlines"),
    ("vnairlines", "vnairlines"),
    ("traveloka", "traveloka"),
    ("agoda", "agoda"),
    # Global
    ("google drive", "google_drive"),
    ("gmail", "gmail"),
    ("youtube", "youtube"),
    ("gemini", "gemini"),
    ("google", "google"),
    ("github", "github"),
    ("gitlab", "gitlab"),
    ("stackoverflow", "stackoverflow"),
    ("stack overflow", "stackoverflow"),
    ("hugging face", "huggingface"),
    ("huggingface", "huggingface"),
    ("discord", "discord"),
    ("messenger", "messenger"),
    ("facebook", "facebook"),
    ("instagram", "instagram"),
    ("threads", "threads"),
    ("whatsapp", "whatsapp"),
    ("telegram", "telegram"),
    ("tiktok", "tiktok"),
    ("twitter", "x"),
    ("linkedin", "linkedin"),
    ("reddit", "reddit"),
    ("pinterest", "pinterest"),
    ("snapchat", "snapchat"),
    ("outlook", "outlook"),
    ("hotmail", "outlook"),
    ("onedrive", "onedrive"),
    ("microsoft teams", "teams"),
    ("ms teams", "teams"),
    ("microsoft", "microsoft"),
    ("azure", "azure"),
    ("icloud", "icloud"),
    ("apple", "apple"),
    ("aws", "aws"),
    ("amazon", "amazon"),
    ("cloudflare", "cloudflare"),
    ("docker", "docker"),
    ("chatgpt", "openai"),
    ("openai", "openai"),
    ("claude", "claude"),
    ("anthropic", "claude"),
    ("vercel", "vercel"),
    ("netlify", "netlify"),
    ("notion", "notion"),
    ("figma", "figma"),
    ("canva", "canva"),
    ("slack", "slack"),
    ("zoom", "zoom"),
    ("trello", "trello"),
    ("jira", "jira"),
    ("atlassian", "atlassian"),
    ("linear", "linear"),
    ("replit", "replit"),
    ("dropbox", "dropbox"),
    ("mega", "mega"),
    ("adobe", "adobe"),
    ("medium", "medium"),
    ("wordpress", "wordpress"),
    ("shopify", "shopify"),
    ("ebay", "ebay"),
    ("zoho", "zoho"),
    ("oracle", "oracle"),
    ("steam", "steam"),
    ("epic games", "epic"),
    ("epic", "epic"),
    ("riot", "riot"),
    ("valorant", "riot"),
    ("league of legends", "riot"),
    ("playstation", "playstation"),
    ("psn", "playstation"),
    ("xbox", "xbox"),
    ("twitch", "twitch"),
    ("spotify", "spotify"),
    ("netflix", "netflix"),
    ("paypal", "paypal"),
    ("stripe", "stripe"),
    ("wise", "wise"),
    ("binance", "binance"),
    ("coinbase", "coinbase"),
    ("proton", "proton"),
    ("bitwarden", "bitwarden"),
    ("airbnb", "airbnb"),
    ("booking", "booking"),
    ("duolingo", "duolingo"),
    ("coursera", "coursera"),
    ("udemy", "udemy"),
    ("npm", "npm"),
    ("pypi", "pypi"),
)

_EXACT_SHORT_ALIASES: dict[str, str] = {
    "fb": "facebook",
    "ig": "instagram",
    "gg": "google",
    "yt": "youtube",
    "tg": "telegram",
    "x": "x",
    "ms": "microsoft",
    "mb": "mbbank",
    "be": "be",
    "vc": "vietcombank",
    "dvc": "dichvucong",
}

_BRAND_TOKEN_RE = re.compile(r"[a-z0-9]+")
_CAMEL_RE = re.compile(r"([a-z])([A-Z])")


def _extract_host(url: str) -> str:
    raw = (url or "").strip().lower()
    if not raw:
        return ""
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
        return (parsed.hostname or raw).lower()
    except Exception:
        return raw


@lru_cache(maxsize=512)
def resolve_brand_icon(title: str, url: str = "") -> str | None:
    """Return a bundled brand SVG key (without extension) if matched, else None."""
    host = _extract_host(url)
    if host:
        for pattern, icon_key in _DOMAIN_RULES:
            if pattern in host:
                return icon_key

    norm_title = " ".join((title or "").strip().lower().split())
    if not norm_title:
        return None

    if norm_title in _EXACT_SHORT_ALIASES:
        return _EXACT_SHORT_ALIASES[norm_title]

    for alias, icon_key in _TITLE_ALIASES:
        if len(alias) <= 3:
            if alias in _BRAND_TOKEN_RE.findall(norm_title):
                return icon_key
        elif alias in norm_title:
            return icon_key

    return None


def brand_icon_src(icon_key: str) -> str:
    return f"brand_icons/{icon_key}.svg"


def group_glyph_src(icon_key: str) -> str:
    key = icon_key if icon_key in GROUP_GLYPH_KEYS else "folder"
    return f"glyphs/{key}.svg"


def smart_monogram(title: str) -> str:
    """Build a crisp 1-2 character monogram fallback (e.g., HomeCredit -> HC)."""
    cleaned = (title or "").strip()
    if not cleaned:
        return "?"
    parts = [p for p in re.split(r"[\s_\-./]+", cleaned) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    camel_parts = _CAMEL_RE.sub(r"\1 \2", cleaned).split()
    if len(camel_parts) >= 2:
        return (camel_parts[0][0] + camel_parts[1][0]).upper()
    return cleaned[0].upper()

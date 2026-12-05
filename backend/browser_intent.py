"""Explicit chat commands for the browser. Never infer actions from page content."""
import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlparse

SITES = {
    'amazon': 'https://www.amazon.de', 'galaxus': 'https://www.galaxus.ch',
    'digitec': 'https://www.digitec.ch', 'tutti': 'https://www.tutti.ch',
    'ricardo': 'https://www.ricardo.ch', 'reddit': 'https://www.reddit.com',
    'google': 'https://www.google.com', 'duckduckgo': 'https://duckduckgo.com',
    'wikipedia': 'https://en.wikipedia.org', 'youtube': 'https://www.youtube.com',
    'opentable': 'https://www.opentable.com',
}

@dataclass(frozen=True)
class BrowserCommand:
    action: str
    url: Optional[str] = None
    query: str = ''
    language: str = 'en'
    sort_by: str = 'relevance'
    reply: str = ''


def web_url(value: str) -> str:
    value = value.strip().rstrip('.,!?')
    if '://' not in value:
        value = 'https://' + value
    parsed = urlparse(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Bitte eine gültige HTTP- oder HTTPS-Website angeben.')
    return value


def mentioned_url(text: str) -> Optional[str]:
    match = re.search(r'https?://[^\s<>"\)]+|\b(?:www\.)?[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|de|ch|at|org|net|io|ai|co\.uk)(?:/[^\s<>"\)]*)?', text, re.I)
    if match:
        return web_url(match.group())
    for name, url in SITES.items():
        if re.search(r'\b' + name + r'\b', text, re.I):
            return url
    return None


def parse_browser_command(text: str, previous_url: Optional[str] = None, force: bool = False) -> Optional[BrowserCommand]:
    text = text.strip()
    low = text.casefold()
    german = bool(re.search(r'\b(öffne|öffnen|suche|such|finde|bitte|stopp|abbrechen|zurück|vorwärts|scrolle|lade|prüfe|recherchiere)\b', low))
    lang = 'de' if german else 'en'
    if re.fullmatch(r'(?:ok(?:ay)?[,.]?\s+|please\s+|bitte\s+)*(?:stop|stopp|stoppen|cancel|abbrechen|halt)(?:\s+(?:it|that|everything|the (?:task|browser)|browser|alles|die aufgabe))?(?:\s+(?:please|bitte))?[.! ]*', low):
        return BrowserCommand('stop', language=lang)
    # A mention, quotation, negative request or help question is not authorization.
    if not force and (re.search(r"\b(don't|do not|dont|nicht|never|how (?:do|can)|how to|wie kann)\b", low) or low.startswith(('"', '“', "'"))):
        return None
    url = mentioned_url(text)
    browser = bool(re.search(r'\b(browser|handoff|hand off|web|online)\b', low))
    opening = bool(re.search(r'\b(open|öffne|öffnen|visit|navigate|go to|gehe zu|geh auf|ruf auf)\b', low))
    searching = bool(re.search(r'\b(search|find|look for|look up|suche|such|finde|recherchiere|prüfe|check (?:the )?(?:price|how much))\b', low))
    if previous_url and re.fullmatch(r'(?:please |bitte )?(?:go back|back|zurück|gehe zurück|go forward|forward|vorwärts|reload|refresh|neu laden|scrolle? (?:nach )?(?:unten|oben)|scroll (?:down|up))(?: please| bitte)?[.! ]*', low):
        action = 'back' if 'back' in low or 'zurück' in low else 'forward' if 'forward' in low or 'vorwärts' in low else 'scroll_up' if 'up' in low or 'oben' in low else 'scroll_down' if 'scroll' in low else 'reload'
        return BrowserCommand(action, previous_url, language=lang)
    if not (force or ((opening or searching) and (url or browser or previous_url))):
        return None
    if re.search(r'\b(checkout|buy|purchase|order|bestell\w*|kauf\w*|book (?:me )?(?:a |the )?(?:table|flight|hotel|room|ticket)|buchen|reservier\w*|sign in|log in|anmelden)\b', low):
        return BrowserCommand('unsupported', url, language=lang)
    url = url or previous_url
    if searching or (force and not opening):
        query = re.sub(r'^.*?\b(?:search(?:\s+for)?|find|look for|look up|suche|such|finde|recherchiere|prüfe)\s+', '', text, count=1, flags=re.I)
        query = re.sub(r'^(?:on|auf|bei|in)\s+\S+\s+(?:for|nach)\s+', '', query, flags=re.I)
        site_names = list(SITES) + ([urlparse(url).hostname.removeprefix('www.')] if url else [])
        site_pattern = '|'.join(re.escape(name) for name in site_names)
        query = re.sub(r'^(?:' + site_pattern + r')\s+(?:for|nach)\s+', '', query, flags=re.I)
        query = re.sub(r'^(?:me|mir)\s+', '', query, flags=re.I)
        query = re.sub(r'\s+(?:on|auf|bei|in)\s+(?:(?:your|the|deinem|dem)\s+browser|(?:https?://)?(?:www\.)?[\w.-]+(?::\d+)?(?:/\S*)?)(?:\s+(?:please|bitte))?[.! ]*$', '', query, flags=re.I)
        query = re.sub(r'\s+(?:please|bitte)[.! ]*$', '', query, flags=re.I).strip(' .')
        return BrowserCommand('search', url or 'https://duckduckgo.com', query, lang)
    return BrowserCommand('open' if url else 'clarify', url, language=lang)

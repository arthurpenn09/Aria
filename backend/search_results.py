"""Conservative price comparisons using only observed, single-currency prices."""
import re
from decimal import Decimal, InvalidOperation


def listed_price(value):
    value = (value or '').replace('\u00a0', ' ').strip()
    # A range, installment, or multiple currency amounts is not a single price.
    if re.search(r'[/–—]|\b(month|monat|from|ab)\b|\d\s*-\s*\d', value, re.I):
        return None
    currencies = re.findall(r'CHF|EUR|USD|GBP|€|£|\$', value, re.I)
    numbers = re.findall(r"\d[\d.,'’]*(?:[ ]\d{3})*(?:[.,]\d{2})?", value)
    if len(currencies) != 1 or len(numbers) != 1:
        return None
    token = currencies[0].upper()
    currency = {'€': 'EUR', '£': 'GBP'}.get(token, token)
    # '$' alone does not tell us USD versus CAD/AUD; compare only other '$' prices.
    number = re.sub(r"[ '’]", '', numbers[0])
    if ',' in number and '.' in number:
        decimal = ',' if number.rfind(',') > number.rfind('.') else '.'
        number = number.replace('.' if decimal == ',' else ',', '').replace(decimal, '.')
    elif ',' in number or '.' in number:
        separator = ',' if ',' in number else '.'
        parts = number.split(separator)
        if len(parts[-1]) == 2 and len(parts) == 2:
            number = '.'.join(parts)
        elif all(len(part) == 3 for part in parts[1:]):
            number = ''.join(parts)
        else:
            return None
    try:
        amount = Decimal(number)
        return (currency, amount) if amount.is_finite() and amount >= 0 else None
    except InvalidOperation:
        return None


def compare_prices(results, language='en'):
    groups = {}
    unpriced = []
    for item in results:
        price = listed_price(item.get('price'))
        if price is None:
            unpriced.append(item)
        else:
            currency, amount = price
            groups.setdefault(currency, []).append((amount, item))
    if not groups:
        raise ValueError('Keine vergleichbaren Preise für passende Ergebnisse gefunden.' if language == 'de'
                         else 'No comparable listed prices found for matching results.')
    ordered, winners = [], []
    for currency in sorted(groups):
        entries = sorted(groups[currency], key=lambda entry: entry[0])
        ordered.extend(item for _, item in entries)
        item = entries[0][1]
        format_label = f" ({item['format']})" if item.get('format') else ''
        winners.append(f"{item['title']}{format_label} — {item['price']}")
    if language == 'de':
        summary = f'Günstigstes passendes Angebot unter den {len(results)} geprüften Ergebnissen'
        summary += ' je Währung' if len(groups) > 1 else ''
        summary += ': ' + '; '.join(winners) + '. Versand und Gesamtkosten sind nicht verifiziert.'
        if unpriced:
            summary += f' {len(unpriced)} Ergebnisse ohne vergleichbaren Preis.'
    else:
        summary = f'Lowest listed price among the {len(results)} matching results checked'
        summary += ' in each currency' if len(groups) > 1 else ''
        summary += ': ' + '; '.join(winners) + '. Shipping and total cost are not verified.'
        if unpriced:
            summary += f' {len(unpriced)} results had no comparable price.'
    return ordered + unpriced, summary

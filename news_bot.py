"""Notizie su 4 titoli -> Telegram. Solo libreria standard (Python 3.9+)."""
import hashlib, html, json, os, re, sys, time
import urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

# nome: (ricerca Google News, il titolo dell'articolo deve contenere questo)
TITOLI = {
    "STELLANTIS": ('Stellantis', r"stellantis"),
    "INTESA": ('"Intesa Sanpaolo"', r"intesa sanpaolo|banca intesa|\bintesa\b.*\b(banca|messina|titolo|utile)\b"),
    "STM": ('STMicroelectronics OR STMicro', r"stmicro|\bSTM\b"),
    "LEONARDO": ('Leonardo (titolo OR difesa OR commessa OR Cingolani OR defence)',
                 r"^(?=.*\bleonardo\b)(?!.*(dicaprio|da vinci|pieraccioni|bonucci))"),
}
LINGUE = [("it", "IT", "IT:it"), ("en-US", "US", "US:en")]
FORTI = r"trimestral|semestral|guidance|utile|ricavi|dividend|buyback|rating|target price|upgrade|downgrade|commessa|contratto|acquisi|fusione|opa\b|sospes|profit warning|dazi|earnings|results|merger|acquisition|contract|order|tariff"
STATO = Path(__file__).with_name("viste.json")
MAX_ORE, MAX_INVII = 24, 15


def scarica(query, hl, gl, ceid):
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": f"{query} when:1d", "hl": hl, "gl": gl, "ceid": ceid})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def leggi(xml, regola, adesso):
    for item in ET.fromstring(xml).iter("item"):
        titolo = item.findtext("title", "").strip()
        fonte = item.findtext("source", "").strip()
        if fonte and titolo.endswith(" - " + fonte):
            titolo = titolo[: -len(fonte) - 3]
        try:
            data = parsedate_to_datetime(item.findtext("pubDate", ""))
        except (TypeError, ValueError):
            continue
        if adesso - data > timedelta(hours=MAX_ORE) or not re.search(regola, titolo, re.I):
            continue
        chiave = hashlib.sha1(re.sub(r"\W+", "", titolo.lower()).encode()).hexdigest()[:16]
        yield {"k": chiave, "titolo": titolo, "fonte": fonte, "data": data,
               "link": item.findtext("link", "")}


def telegram(testo):
    """Invia a tutti i Chat ID (separati da virgola). Errore solo se non arriva a nessuno."""
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage"
    destinatari = [c.strip() for c in os.environ["TELEGRAM_CHAT_ID"].split(",") if c.strip()]
    riusciti = 0
    for numero, chat in enumerate(destinatari, 1):
        dati = urllib.parse.urlencode({"chat_id": chat, "text": testo, "parse_mode": "HTML",
                                       "disable_web_page_preview": "true"}).encode()
        try:
            urllib.request.urlopen(url, data=dati, timeout=20).read()
            riusciti += 1
        except Exception as e:
            print(f"ERRORE destinatario {numero}: {e}", file=sys.stderr)
    if not riusciti:
        raise RuntimeError("nessun destinatario raggiunto")


def messaggio(nome, n):
    try:
        from zoneinfo import ZoneInfo
        ora = n["data"].astimezone(ZoneInfo("Europe/Rome"))
    except Exception:
        ora = n["data"].astimezone()
    segno = "🔴 " if re.search(FORTI, n["titolo"], re.I) else ""
    return (f"{segno}<b>{nome}</b> · {ora:%d/%m %H:%M}\n{html.escape(n['titolo'])}\n"
            f"<a href=\"{html.escape(n['link'])}\">{html.escape(n['fonte'] or 'apri')}</a>")


def giro():
    adesso = datetime.now(timezone.utc)
    primo = not STATO.exists()
    viste = {} if primo else json.loads(STATO.read_text())
    nuove, errori, riuscite = [], [], 0
    for nome, (query, regola) in TITOLI.items():
        for lingua in LINGUE:
            try:
                for n in leggi(scarica(query, *lingua), regola, adesso):
                    k = f"{nome}:{n['k']}"
                    if k not in viste and all(k != x[0] for x in nuove):
                        nuove.append((k, nome, n))
                riuscite += 1
            except Exception as e:
                errori.append(f"{nome}/{lingua[0]}: {e}")
    for e in errori:
        print("ERRORE", e, file=sys.stderr)
    if not riuscite:
        raise RuntimeError("nessun feed leggibile")
    if primo:  # al primo avvio non invia l'arretrato
        telegram("✅ Bot notizie attivo: Stellantis, Intesa, STM, Leonardo.")
        viste = {k: adesso.timestamp() for k, _, _ in nuove}
    else:
        for k, nome, n in sorted(nuove, key=lambda x: x[2]["data"])[:MAX_INVII]:
            telegram(messaggio(nome, n))
            viste[k] = adesso.timestamp()
            STATO.write_text(json.dumps(viste))
            time.sleep(1)
    limite = adesso.timestamp() - 7 * 86400
    STATO.write_text(json.dumps({k: t for k, t in viste.items() if t > limite}))
    print(f"{len(nuove)} notizie nuove")


if __name__ == "__main__":
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":  # avvio a mano = prova
        telegram("✅ Prova: il bot notizie ti raggiunge.")
    giro()

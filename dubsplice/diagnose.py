"""Diagnose: Was ist aufgefallen, woran liegt es, und was kann man tun?

findings() fasst die vielen Einzelbefunde eines Auftrags zusammen: Gehören mehrere zur selben Ursache, gibt es einen Eintrag mit allen Stellen.
explain() macht aus einer Fehlermeldung (oft von ffmpeg) eine verständliche Erklärung. Geändert wird hier nie etwas."""
import re

from .ff import fmt_time

ACT, LISTEN, INFO = 2, 1, 0             # handeln | anhören | nur zur Kenntnis
NAMES = {ACT: "Bitte handeln", LISTEN: "Bitte anhören", INFO: "Gut zu wissen"}


def _join(places, gap=3.0):
    """Stellen ordnen, dicht benachbarte zusammenfassen."""
    out = []
    for a, b in sorted((float(a), float(b)) for a, b in places):
        if out and a - out[-1][1] <= gap:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def where(places, most=6):
    """Stellen als Text."""
    t = [fmt_time(a, ms=False) + (f"–{fmt_time(b, ms=False)}" if b - a >= 1 else "") for a, b in places[:most]]
    return ", ".join(t) + (f" und {len(places) - most} weitere" if len(places) > most else "")


def _n(k, one, many):
    """„An einer Stelle“ / „An 3 Stellen“"""
    return one if k == 1 else many.format(k)


def _num(x, unit):
    return f"{x:.1f} {unit}".replace(".", ",")


def _edition(alone, ends, res):
    """Welche Art Fassung ist die anzupassende vermutlich? Satz oder ''."""
    r = float(res["ratio"])
    less = [p for p in alone if p not in ends and p[1] - p[0] >= 4 and p[0] > 60]
    more = [(a / r, b / r) for a, b in res.get("unused_de") or [] if b - a >= 4]
    more = [p for p in more if p[0] > 60 and p[1] < float(res["G_dur"]) - 120]
    s, m = sum(b - a for a, b in less), sum(b - a for a, b in more)
    if len(less) >= 3 and s > 3 * m:
        return f"Die anzupassende Fassung ist gekürzt: {len(less)} Szenen fehlen, zusammen {s:.0f} s. So sehen oft Fernseh- oder Jugendfassungen aus"
    if len(more) >= 3 and m > 3 * s:
        return f"Die anzupassende Fassung ist länger: {len(more)} zusätzliche Szenen, zusammen {m:.0f} s. Vermutlich eine Langfassung, oder die Referenz ist gekürzt"
    if len(less) >= 3 and len(more) >= 3:
        return f"Beide Fassungen sind verschieden geschnitten: {len(less)} Szenen fehlen, {len(more)} sind zusätzlich"
    return ""


def findings(job, res, segs, warns, rn, an):
    """[dict(level, title, cause, advice, places=[[von, bis]])], das Wichtigste zuerst."""
    out, used = [], []

    def add(level, title, cause, advice, places=(), covers=()):
        out.append(dict(level=level, title=title, cause=cause, advice=advice, places=_join(places)))
        used.extend(covers)
    checks = res.get("checks") or []

    # --- die Datei selbst
    fc = res.get("final_check") or {}
    if fc and not fc.get("ok", True):
        add(ACT, "Die fertige Datei hat Mängel", "; ".join(fc["problems"]) + ".",
            "Den Auftrag noch einmal rechnen. Bleibt es dabei, mit eingeschaltetem Debug-Modus wiederholen und einen Fehlerbericht erstellen.")
    used.append("Kontrolle der fertigen Datei")
    foreign = sum(s["b"] - s["a"] for s in segs if s["src"] == "en" and not s.get("alt")) / max(1.0, float(res["E_dur"]))
    if (res.get("stretched") or {}).get("stretched") and not job.aspect:
        x, y = (f"{v:.2f}".replace(".", ",") for v in res["stretched"]["ar"])
        add(LISTEN, "Eine der beiden Fassungen zeigt das Bild gestreckt", f"Beide zeigen denselben Ausschnitt, {rn} aber in {x}:1 und {an} in {y}:1. Eines davon ist falsch gekennzeichnet, der fertige Film hat das der Referenz.",
            "Auf Gesichter und Kreise achten. Wirken sie zu breit oder zu schmal, unter „Verbessern“ mit „Bildformat berichtigen“ das andere wählen, ohne neue Berechnung.", covers=[])
    if res.get("alien"):
        add(ACT, "Die beiden Fassungen zeigen verschiedene Aufnahmen", f"Nur an {res['alien']['same'] * 100:.0f} % der Stellen bewegt sich dasselbe im Bild. Der Film wurde vermutlich in zwei Fassungen gedreht oder völlig neu geschnitten.",
            "Eine Bildfassung suchen, die zur Synchronfassung gehört. Mit dieser hier passt der Ton nie richtig zu den Lippen.",
            covers=["Die beiden Fassungen zeigen offenbar", "Die beiden Fassungen sind sehr verschieden", "Auffällig:"])
    elif res.get("plaus") and foreign <= 0.2 and not res.get("different"):
        add(LISTEN, "Die Fassungen haben wenig gemeinsamen Ton", "Nur ein kleiner Teil ließ sich am Ton wiedererkennen. Das kommt bei viel Dialog oder neuer Musik vor.",
            "Einige Stellen über den Film verteilt anhören.", covers=["Auffällig:"])
    elif len(res.get("different") or []) == 1 and "Bildformat" in res["different"][0] and not res.get("plaus") and foreign <= 0.05:
        add(INFO, "Die Fassungen haben ein anderes Bildformat", res["different"][0][0].upper() + res["different"][0][1:] + ". Das Bild ist anders beschnitten oder verzerrt gespeichert.",
            "Nichts zu tun: Bild und Länge kommen aus der Referenz, und der Ton passt.", covers=["Die beiden Fassungen sind sehr verschieden"])
    elif res.get("plaus") or res.get("different"):
        diff = res.get("different") or []
        why = "; ".join(diff) or f"{foreign * 100:.0f} % des Films mussten mit {rn} gefüllt werden"
        add(ACT if foreign > 0.2 or len(diff) >= 2 else LISTEN, "Die beiden Fassungen passen schlecht zusammen", why + ".",
            "Prüfen, ob es wirklich derselbe Film und dieselbe Folge ist. Stimmt beides, die Empfindlichkeit auf „Tolerant“ stellen oder eine zweite "
            "Fassung dazunehmen.", covers=["Die beiden Fassungen sind sehr verschieden", "Auffällig:"])

    # --- Schäden an der Quelle
    lost = res.get("lost")
    if lost and lost["total"] < 0.5:
        add(INFO, f"In der Aufnahme fehlt an {lost['steps']} Stellen ein winziges Stück Ton, zusammen {lost['total'] * 1000:.0f} ms", "Beim Digitalisieren sind einzelne Ton-Pakete verloren gegangen.",
            "Nichts zu tun: DubSplice hat es ausgeglichen.", covers=["In der Aufnahme ("])
    elif lost:
        add(LISTEN, f"In der Aufnahme fehlt an {lost['steps']} Stellen Ton, zusammen {lost['total']:.0f} s",
            "Beim Digitalisieren sind Ton-Pakete verloren gegangen, das passiert vor allem bei VHS. DubSplice hat jede Stelle ausgeglichen, der "
            "verlorene Ton selbst ist aber nicht mehr da.",
            "Stichproben anhören. Ein Wort kann abgeschnitten sein. Besser wird es nur mit einer anderen Aufnahme, zum Beispiel als zweite Fassung.",
            covers=["In der Aufnahme ("])
    noted = [w for w in warns if w.startswith("Quelle ")]
    if noted:
        add(LISTEN, "Eine Quelldatei ist beschädigt oder unvollständig", " ".join(noted),
            "Die Datei neu besorgen oder neu kopieren. Sonst das Ende und die gemeldeten Stellen anhören.", covers=["Quelle "])

    odd = [w for w in warns if "klingt nach" in w]
    if odd:
        add(LISTEN, odd[0].rstrip("."), "Entweder ist die falsche Tonspur gewählt, oder die Sprache ist falsch eingestellt.",
            "Kurz hineinhören. Stimmt die Spur, die eingestellte Sprache ändern: Sie steht als Name und Kennzeichen in der neuen Datei.", covers=["klingt nach"])

    # --- Ton gegen Bild und Dialog
    dia = res.get("dialog") or []
    if dia:
        most = max(abs(x["lag"]) for x in dia)
        sure = any(x.get("sure") for x in dia)
        add(LISTEN, _n(len(dia), "An einer Stelle", "An {} Stellen") + " liegt der Dialog vielleicht daneben, " + ("um " if len(dia) == 1 else "bis zu ") + _num(most, "s"),
            "Dort wird in der neuen Spur zu anderen Zeiten gesprochen als im Original. " + (
                "Auch die Geräusche sprechen für einen Versatz." if sure else
                "Das kann ein Versatz sein oder nur eine freiere Übersetzung, die früher oder später einsetzt."),
            "Stelle ansehen. Passen die Lippen nicht, den Satz unter „Verbessern“, „Stellen von Hand korrigieren“ zuordnen.",
            [(x["a"], x["b"]) for x in dia], ["Dialog ("])
    sil = res.get("silent") or []
    if sil:
        add(LISTEN, _n(len(_join(sil)), "An einer Stelle", "An {} Stellen") + " fehlen Stimmen", "Im Original wird dort gesprochen, in der neuen Spur nicht. Entweder ist die Fassung dort stumm, oder "
            "die Szene wurde nicht synchronisiert.", f"Anhören. Fehlt wirklich etwas, dort {rn} einsetzen.", sil, ["Im Original wird hier gesprochen"])

    if far := [x for x in res.get("own") or [] if abs(x[2]) >= 0.6]:
        add(INFO, f"In der Fassung {an} laufen Bild und Ton auseinander, um bis zu {max(abs(x[2]) for x in far):.1f} s".replace(".", ","), "Gemessen am Ton, den beide Fassungen gemeinsam haben. Wer die Datei selbst abspielt, hört ab " + fmt_time(far[0][0], ms=False) + " den falschen Satz zum Bild.",
            "Nichts zu tun: Zugeordnet ist nach dem Ton, das Bild dieser Fassung wurde dafür zurechtgerückt.")
    pace = res.get("pace")
    if pace:
        add(ACT, "Das Tempo wechselt von Szene zu Szene",
            "Gemessen am Bild: Manche Szenen laufen mit " + f"{100 * pace[0]:.1f}".replace(".", ",") + " %, andere mit " + f"{100 * pace[1]:.1f}".replace(".", ",") + " % der Referenz. Manche Sender und Anbieter kürzen Filme so, ohne zu schneiden. Mit einem festen Tempo entstehen dabei viele kleine Stücke.",
            "Unter „Neuer Film“ beide Dateien wählen und bei „Schwankt das Tempo?“ messen lassen. Die begradigte Aufnahme wird gleich ausgewählt, damit passt der Film viel besser.")
    av = res.get("avsync")
    if av:
        late = an if av["apart"] > 0 else rn          # Diese Fassung hat den späteren Ton
        add(INFO, f"Ton und Bild liegen in beiden Quellen verschieden, um {_num(abs(av['apart']), 's')}", f"Gemessen am Bild kommt der Ton der Fassung {late} später. " + (
            "Welche der beiden falsch liegt, ist unklar." if av["wrong"] is None else f"An den Kameraschnitten gemessen liegt die Fassung {(rn, an)[av['wrong']]} neben ihrem eigenen Bild."),
            "Die neue Spur ist nach dem Originalton der Referenz ausgerichtet. " + ("Wirken im fertigen Film beide Sprachen versetzt, liegt das an der Referenz. Die neue Spur lässt sich mit „Ganze Spur verschieben“ verrücken." if av["wrong"] == 0 else "Der Unterschied ist damit ausgeglichen."))

    dull = res.get("dull")
    if dull:
        add(INFO, f"Die Fassung {an} klingt deutlich dumpfer als das Original", f"An denselben Stellen fehlen ihr um {_num(dull['hz'] / 1000, 'kHz')} rund {dull['db']:.0f} dB. Das ist typisch für Videobänder.",
            "Mit „Dumpfen Ton aufhellen“ wird sie klarer, bei hörbarem Bandrauschen zusammen mit „Alten Ton auffrischen“. Am besten zuerst 30 Sekunden testen. Der gespeicherte Schnittplan lässt sich dafür wiederverwenden.")

    # --- Bild
    calm = [c for c in checks if "läuft also durch" in c.get("detail", "")]
    bad = [(s["a"], s["b"]) for s in segs if s.get("video_bad")]
    inside = [p for p in bad if any(c["a"] - 1 <= p[0] and p[1] <= c["b"] + 1 for c in calm)]
    other = [p for p in bad if p not in inside]
    if calm or inside:
        add(INFO, "Das Bild der Aufnahme ist stellenweise gestört", "Davor und danach passt alles beim selben Versatz, nur das Bild lässt sich dort nicht vergleichen. Typisch "
            "sind durchlaufende oder verzerrte Bilder alter Videobänder.", "Nichts zu tun: Das Bild der neuen Datei kommt aus der Referenz, und der Ton läuft weiter.",
            [(c["a"], c["b"]) for c in calm] + inside)
    if other:
        add(LISTEN, _n(len(_join(other)), "An einer Stelle", "An {} Stellen") + " zeigen die Fassungen verschiedene Bilder",
            "Entweder ist dort eine andere Einstellung oder Szene zu sehen, oder das Bild ist gestört.",
            f"Ansehen. Passt der Ton nicht zur Szene, in der Kontrolle vor dem Schreiben {rn} wählen.", other)
    used.append("Bildkontrolle:")
    out += res.get("picture") or []

    # --- Szenen, die es nur in der Referenz gibt
    alone = _join([(s["a"], s["b"]) for s in segs if s["src"] == "en" and not s.get("alt") and not s.get("glitch")], 1.0)
    E = float(res["E_dur"])
    ends = [p for p in alone if (p[0] < 1 or p[1] > E - 1) and p[1] - p[0] >= 60]
    if ends and not (res.get("trimmed") or 0):
        both = len(ends) == 2
        add(LISTEN, f"Die Referenz {'beginnt und endet' if both else 'beginnt' if ends[0][0] < 1 else 'endet'} mit " + " und ".join(f"{(b - a) / 60:.0f}" for a, b in ends) + f" Minuten, die es in der Fassung {an} nicht gibt",
            "Oft sind das Trailer und Hinweise einer Videokassette. Es kann aber auch sein, dass die Aufnahme später begann oder früher aufhörte.",
            "Kurz ansehen. Gehört es nicht zum Film, „Fremden Anfang und Schluss abschneiden“ wählen und mit dem gespeicherten Projekt neu schreiben.", ends)
    inner = [p for p in alone if p not in ends and p[1] - p[0] >= 10]
    if inner:
        add(LISTEN, _n(len(inner), "Eine Szene gibt", "{} Szenen gibt") + f" es nur auf {rn}, zusammen {sum(b - a for a, b in inner):.0f} s", f"Sie fehlen in der Fassung {an}, zum Beispiel weil sie fürs Fernsehen gekürzt war.",
            "Nichts zu tun, oder eine zweite Fassung dazunehmen. Forced-Untertitel für solche Stellen kann DubSplice erstellen.", inner)

    # --- Entscheidungen
    edge = [c for c in checks if c["kind"] in ("head", "tail")]
    if edge:
        add(INFO, {("head",): "Der Filmanfang ist anders", ("tail",): "Das Filmende ist anders"}.get(tuple(c["kind"] for c in edge), "Anfang und Ende sind anders"),
            "Logos, Vorspann und Abspann unterscheiden sich oft zwischen den Fassungen.",
            f"Meist nichts zu tun. Dort läuft jetzt {'der Originalton' if all(c['choice'] == 'en' for c in edge) else 'die gewählte Fassung'}.",
            [(c["a"], c["b"]) for c in edge])
    rest = [c for c in checks if c not in calm and c not in edge and not any(a < c["b"] and b > c["a"] for a, b in other)]     # sonst steht es schon oben
    if rest:
        add(LISTEN, _n(len(rest), "Eine Stelle war", "{} Stellen waren") + " nicht eindeutig", "Ton und Bild gaben dort keine klare Antwort: " + "; ".join(sorted({c["title"] for c in rest})) + ".",
            "Anhören. „Vor dem Schreiben unsichere Stellen zeigen“ lässt dich beim nächsten Mal selbst entscheiden.", [(c["a"], c["b"]) for c in rest])
    seen = [r for r in res.get("why") or [] if r.get("open")]
    if seen:
        add(LISTEN, _n(len(seen), f"Zu einer Lücke mit {rn}", "Zu {} Lücken mit " + rn) + " gibt es vielleicht doch passenden Ton",
            f"Die Fassung {an} hat dort ungefähr gleich viel Ton, er ließ sich aber nicht sicher zuordnen.",
            "Anhören und bei Bedarf von Hand zuordnen.", [(r["a"], r["b"]) for r in seen])

    loose = res.get("loose") or []
    if loose:
        add(LISTEN, _n(len(loose), "Ein Bereich ließ", "{} Bereiche ließen") + " sich nicht genau messen", "Dort gab es weder gemeinsame Geräusche noch ein vergleichbares Bild, der Versatz ist geschätzt.",
            "Auf die Lippen achten. Passen sie nicht, die Sätze dort von Hand zuordnen.", loose, ["Feinabgleich nicht möglich"])

    # --- Übergänge
    cuts = res.get("cuts") or []
    fine = [c["t"] for c in cuts if c["points"] >= 80]
    # Der Pegelsprung ist vor dem Schreiben geschätzt. Klingt der fertige Übergang gut, ist er erledigt
    jump = [s["a"] for s in segs if s.get("level_jump") is not None and not any(abs(s["a"] - t) < 0.05 for t in fine)]
    rough = [c for c in cuts if c["points"] < 60]
    if rough:
        jump = [t for t in jump if not any(abs(t - c["t"]) < 0.05 for c in rough)]
        add(LISTEN, _n(len(rough), "Ein Übergang ist", "{} Übergänge sind") + " vermutlich zu hören", "Vor und nach dem Schnitt klingt der Hintergrund verschieden: " + "; ".join(sorted({w.split(" um ")[0] for c in rough for w in c["why"]})) + ".",
            "Kurz hineinhören. In der Kontrolle vor dem Schreiben lässt sich der Schnitt in eine Pause verschieben oder die Lautstärke je Stück ändern.", [(c["t"], c["t"]) for c in rough])
    if jump:
        add(LISTEN, _n(len(jump), "An einem Schnitt", "An {} Schnitten") + " ändert sich die Lautstärke deutlich", "Dort stoßen zwei verschiedene Stücke aneinander, die nicht gleich laut sind.",
            "Kurz hineinhören. In der Kontrolle vor dem Schreiben lässt sich die Lautstärke je Stück anpassen.", [(t, t) for t in jump])
    used.append("Pegelsprung")
    talk = [x["at"] for x in res.get("transitions") or [] if x.get("de_speech")]
    talk += [t for t in res.get("chopped") or [] if not any(abs(t - x) < 0.3 for x in talk)]
    if talk:
        add(LISTEN, _n(len(talk), "Ein Übergang liegt", "{} Übergänge liegen") + " mitten in einem Satz", "In der Nähe gab es keine Sprechpause. Ein Wort kann abgeschnitten sein.",
            "Anhören. In der Kontrolle vor dem Schreiben lässt sich der Übergang verschieben.", [(t, t) for t in talk], ["liegt mitten in Sprache"])

    if res.get("better"):
        add(INFO, _n(len(res["better"]), "Eine Stelle kommt", "{} Stellen kommen") + " aus der zweiten Fassung, weil sie dort besser klingt", "Die erste Aufnahme ist dort dumpf, verrauscht oder verzerrt.",
            "Kurz in die Übergänge hineinhören.", res["better"])

    # --- Lautstärke
    lu = res.get("loud") or {}
    if lu.get("new") is not None and lu.get("ref") is not None:
        gap = lu["new"] - lu["ref"]
        short = [w for w in warns if "Lautheitsziel" in w]
        if short:
            add(INFO, f"Die neue Spur bleibt {_num(abs(gap), 'dB')} {'leiser' if gap < 0 else 'lauter'} als das Original",
                "Lauter ging es nicht: Die lautesten Stellen würden übersteuern.", "Nichts zu tun. Es fällt nur beim Umschalten zwischen den Sprachen auf.")
        elif abs(gap) >= 4 and not job.boost:
            add(INFO, f"Die neue Spur ist {abs(gap):.0f} dB {'lauter' if gap > 0 else 'leiser'} als das Original", "Die Quellen sind verschieden laut aufgenommen.",
                "Wen es beim Umschalten stört: Lautstärke „So laut wie der Originalton“ wählen und neu schreiben.")
    used += ["Lautheitsziel", "als der Originalton"]

    if res.get("grades"):
        a, b = res["grades"]
        add(INFO, f"Klangnote nach der Bearbeitung: {b} statt {a} von 100" if b != a else f"Die Bearbeitung ändert die Klangnote nicht ({a} von 100)", "Verglichen sind die anzupassende Tonspur und die fertige.",
            "" if b >= a else "Kurz vergleichen, ob es ohne die Bearbeitung besser klingt.")
    if res.get("turned"):
        k = len(res["turned"])
        add(INFO, _n(k, "Eine Szene ist", "{} Szenen sind") + f" in der Fassung {an} spiegelverkehrt", "Links und rechts sind dort vertauscht, manche Fernsehfassungen machen das. DubSplice hat das beim Vergleichen berücksichtigt.",
            "Nichts zu tun. Im fertigen Film ist nichts gespiegelt, denn das Bild kommt von der Referenz.", res["turned"])
    kind = _edition(alone, ends, res)
    if kind:
        add(INFO, kind, "Geschlossen aus fehlenden und zusätzlichen Szenen.", "")
    gone = res.get("absent") or []
    if gone:
        secs = fmt_time(sum(n for _, n in gone), ms=False)
        add(INFO, f"Deinem Film fehlt eine Szene, {secs} lang" if len(gone) == 1 else f"Deinem Film fehlen {len(gone)} Szenen, zusammen {secs}", f"Es gibt sie nur in der Fassung {an}. War das eine Fernsehaufnahme, kann auch Werbung darunter sein.",
            "Beim fertigen Film auf „Ansehen“ klicken. Dort siehst du jede Szene und kannst sie in eine Langfassung einsetzen.", [(t, t) for t, _ in gone])
    un = res.get("unused_de") or []
    if un:
        r = float(res["ratio"])
        add(INFO, f"{sum(b - a for a, b in un):.0f} s der Fassung {an} werden nicht gebraucht", "Meist sind das Szenen, Werbung oder Vorspann, die es nur dort gibt.",
            f"Nichts zu tun. (Die Zeiten gelten für die Datei mit {an}.)", [(a / r, b / r) for a, b in un])
    used.append("werden nirgends verwendet")
    used += ["Restliche Tempoabweichung", "Übergang/Übergänge unklar"]          # wird ausgeglichen bzw. steckt in den Stellen oben

    # --- was hier niemand eingeordnet hat, geht nicht verloren
    for w in warns:
        if not any(u in w for u in used):
            add(LISTEN if "bitte" in w.lower() else INFO, w, "", "")
    return merge(sorted(out, key=lambda x: -x["level"]))


def merge(items):
    """Befunde wie „Bereich ab 0:12:30: …“, die sich nur in der Zeit unterscheiden, werden einer mit allen Stellen. Der erste gibt den Platz vor."""
    out, seen = [], {}
    for x in items:
        m = re.match(r"Bereich ab ((?:\d+:)?\d+:\d+(?:[.,]\d+)?): (.+)", x["title"], re.S)
        if not m:
            out.append(x)
            continue
        t = sum(float(p.replace(",", ".")) * 60 ** k for k, p in enumerate(reversed(m[1].split(":"))))
        k = (x["level"], m[2])
        if k in seen:
            seen[k]["places"].append([t, t + 1.0])
        else:
            seen[k] = dict(x, places=[[t, t + 1.0]], rest=m[2])
            out.append(seen[k])
    for x in out:
        if (rest := x.pop("rest", None)) and len(x["places"]) > 1:
            x["title"], x["places"] = f"An {len(x['places'])} Stellen: {rest}", sorted(x["places"])
    return out


def summary(items):
    """Ein Satz für alles: was gefunden wurde, nicht wie gut der Film ist"""
    act, ear = sum(x["level"] == ACT for x in items), sum(x["level"] == LISTEN for x in items)
    if act:
        return ("Einen Punkt" if act == 1 else f"{act} Punkte") + " solltest du zuerst ansehen."
    if ear:
        return ("Ein Punkt" if ear == 1 else f"{ear} Punkte") + " zum Nachhören."
    return "Nichts Auffälliges gefunden."


def light(items):
    """Ampel passend zur Diagnose: (Farbe, Satz)."""
    top = max((x["level"] for x in items), default=INFO)
    what = "; ".join(x["title"] for x in items if x["level"] == top) if top else ""
    return ("grün", "gelb", "rot")[top], summary(items) + (f" {what}." if what else "")


def lines(items):
    """Für Protokoll und Kommandozeile."""
    out = ["Diagnose: " + summary(items)]
    for x in items:
        out.append(f"  [{NAMES[x['level']]}] {x['title']}" + (f" (bei {where(x['places'])})" if x["places"] else ""))
        if x["cause"]:
            out.append("      Ursache: " + x["cause"])
        if x["advice"]:
            out.append("      Was tun: " + x["advice"])
    return out


# ---------------------------------------------------------------------------- Fehlermeldungen
_FULL = "Der Speicherplatz ist voll"
ERRORS = [      # (Muster, was, woran es liegt, was tun)
    (r"No space left|ENOSPC|Speicherplatz", _FULL, "Auf dem Laufwerk des Zielordners ist nicht genug frei. Ein Film braucht vorübergehend etwa doppelt so viel wie die fertige Datei.",
     "Platz schaffen oder einen Zielordner auf einem anderen Laufwerk wählen."),
    (r"Operation not permitted|EPERM", "Der Zugriff ist gesperrt", "macOS erlaubt DubSplice diesen Ordner nicht, oft bei Downloads, Schreibtisch oder externen Laufwerken.",
     "Systemeinstellungen → Datenschutz & Sicherheit → Dateien und Ordner: DubSplice oder das Terminal erlauben."),
    (r"Permission denied|Read-only file system|EACCES|WinError 5\b", "In diesen Ordner darf nicht geschrieben werden", "Der Ordner oder das Laufwerk ist schreibgeschützt.",
     "Einen anderen Zielordner wählen."),
    (r"moov atom not found", "Die MP4-Datei ist unvollständig", "Ihr Inhaltsverzeichnis fehlt. Meist wurde ein Download oder eine Aufnahme abgebrochen.",
     "Die Datei noch einmal vollständig besorgen."),
    (r"WinError 32|being used by another process", "Die Datei ist gerade geöffnet", "Ein anderes Programm, oft der Player, hält sie fest.", "Das Programm schließen und den Auftrag wiederholen."),
    (r"WinError 206|File name too long|ENAMETOOLONG", "Ein Dateiname oder Pfad ist zu lang", "Das System begrenzt, wie lang Ordner und Dateiname zusammen sein dürfen, Windows oft auf 260 Zeichen.",
     "Die Filme in einen Ordner mit kurzem Namen legen, zum Beispiel C:\\Filme, oder die Dateien kürzer benennen."),
    (r"CERTIFICATE_VERIFY_FAILED", "Die sichere Verbindung ließ sich nicht prüfen", "Datum und Uhrzeit des Rechners sind falsch, oder ein Virenscanner oder Firmennetz schaltet sich dazwischen.",
     "Datum und Uhrzeit prüfen und es noch einmal versuchen."),
    (r"getaddrinfo failed|nodename nor servname|Name or service not known|Network is unreachable|WinError 1006[01]|timed out", "Keine Verbindung ins Netz",
     "Der Rechner ist offline, oder der Dienst antwortet gerade nicht.", "Verbindung prüfen und es noch einmal versuchen."),
    (r"Input/output error|WinError (21|1117|483)\b|Device not configured", "Das Laufwerk antwortet nicht mehr", "Es wurde getrennt, ist eingeschlafen oder hat einen Defekt.",
     "Laufwerk neu verbinden. Kommt der Fehler wieder, die Filme bald auf ein anderes Laufwerk kopieren."),
    (r"No such file or directory|cannot find the (file|path)|WinError [23]\b", "Eine Datei ist nicht mehr da", "Sie wurde verschoben oder umbenannt, oder das Laufwerk ist nicht mehr verbunden.",
     "Laufwerk verbinden oder die Datei neu auswählen."),
    (r"Unknown encoder|Encoder .* not found|Unrecognized option", "Diesem ffmpeg fehlt ein Baustein", "Das installierte ffmpeg ist zu alt oder ohne dieses Format gebaut.",
     "ffmpeg erneuern (Mac: brew upgrade ffmpeg) oder ein anderes Zielformat wählen, zum Beispiel FLAC."),
    (r"ffmpeg/ffprobe wurde nicht gefunden", "ffmpeg fehlt", "DubSplice braucht ffmpeg zum Lesen und Schreiben der Filme.", "Mac: brew install ffmpeg. Windows: DubSplice_starten.bat ausführen."),
    (r"Keine Übereinstimmung zwischen den Spuren|kein gemeinsamer Ton", "Die beiden Dateien haben keinen gemeinsamen Ton", "Es sind verschiedene Filme oder Folgen, die falsche Tonspur ist gewählt, "
     "oder die Musik wurde für eine Fassung komplett ersetzt.", "Beide Dateien kurz ansehen und die gewählten Tonspuren prüfen."),
    (r"Konnte keine Tondaten", "Die Tonspur lässt sich nicht lesen", "Sie ist leer, beschädigt oder kopiergeschützt.", "Eine andere Tonspur oder eine andere Quelle wählen."),
    (r"Cannot allocate memory|MemoryError|out of memory", "Der Arbeitsspeicher reicht nicht", "Andere Programme belegen zu viel davon.", "Andere Programme schließen und den Auftrag wiederholen."),
    (r"Invalid data found|Error while decoding|corrupt (decoded|input|packet)", "Eine Quelldatei ist beschädigt", "ffmpeg findet darin Daten, die es nicht versteht. Oft ist ein Download abgebrochen.",
     "Die Datei im Player prüfen und wenn möglich neu besorgen."),
]


def explain(text):
    """Fehlermeldung -> dict(title, cause, advice) oder None, wenn sie unbekannt ist."""
    rows = (text or "").split("\n")
    if rows[0].startswith("ffmpeg-Fehler") and len(rows) > 2:       # die Befehlszeile enthält Filmnamen, die etwas vortäuschen könnten
        del rows[1]
    text = "\n".join(rows)
    for pat, title, cause, advice in ERRORS:
        if re.search(pat, text, re.I):
            return dict(title=title, cause=cause, advice=advice)
    return None

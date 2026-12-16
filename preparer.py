"""Préparer un sujet (n'importe quel dossier de documents) avant un meeting.

Pas de réentraînement du modèle : on lit tout, on découpe en fiches que la recherche retrouvera
pendant la discussion, on écrit un résumé du dossier et le vocabulaire, puis on prépare les
réponses aux questions probables pour s'entraîner. Tout reste sur ce PC (Ollama).
Usage en ligne de commande : preparer.py <dossier> [fr|nl|en]
"""
import base64
import json
import os
import re
import sys
import threading

import moteur

TYPES = (".pdf", ".docx", ".txt", ".md", ".csv", ".png", ".jpg", ".jpeg")
TAILLE = 1500            # caractères par fiche : assez pour un fait complet, assez court pour en mettre 3-4
PEU_DE_TEXTE = 200       # page PDF avec moins de texte = plan, schéma ou scan : on la fait décrire
N_QUESTIONS = 15         # questions d'entraînement préparées
MAX_DOCUMENTS = 300      # au-delà, c'est sûrement le mauvais dossier (tout « Documents », un disque…)
DECRIRE = ("Décris ce document pour quelqu'un qui doit en parler en réunion sans le voir. S'il s'agit d'un "
           "plan ou d'un schéma : type de plan, échelle, pièces ou zones avec leurs surfaces et dimensions, "
           "cotes, niveaux, matériaux, annotations et légende. Recopie exactement tous les textes, chiffres "
           "et unités lisibles. N'invente rien : écris « illisible » si tu ne peux pas lire.")
INDEXER = ("Extrait d'un document du dossier « %s » (source : %s) :\n<<<\n%s\n>>>\n\nRéponds en JSON. "
           "titre : 3 à 8 mots précis qui disent de quoi parle l'extrait. mots_fr, mots_nl, mots_en : 8 à 15 "
           "mots chacun, en français, en néerlandais et en anglais, que quelqu'un utiliserait pour en parler "
           "(noms propres, chiffres clés, termes du métier ET mots de tous les jours : « arbre / boom / tree », "
           "« citerne d'eau de pluie / regenwaterput / rainwater tank »). questions_fr et questions_nl : 3 "
           "questions chacune, en français et en néerlandais, qu'on pourrait me poser en réunion et dont la "
           "réponse est dans cet extrait.")
SYNTHESE = ("Voici le contenu de mon dossier « %s », découpé en fiches (titre, source, début) :\n<<<\n%s\n>>>\n"
            "%s\nRéponds en JSON. resume : 10 à 20 lignes qui résument le dossier pour quelqu'un qui doit en "
            "parler en réunion : de quoi il s'agit, qui, où, quand, les chiffres clés (budget, surfaces, "
            "délais…), les décisions prises et les points ouverts. Seulement ce qui est dans les fiches. "
            "role : si les documents disent qui je suis (mon métier, ma place dans le projet) et le but de "
            "la discussion, 1 à 3 phrases à la première personne ; sinon une chaîne vide. "
            "termes : 30 à 80 termes du dossier (noms de personnes, entreprises, lieux, produits, termes du "
            "métier, sigles), un par élément. questions : les %d questions les plus probables qu'on me posera "
            "en réunion sur ce dossier, des plus probables aux moins probables.")


def _ollama(modele, prompt, images=(), schema=None, longueur=800):
    """Un appel sans flux. Même num_ctx que l'appli : sinon Ollama recharge le modèle."""
    corps = {"model": modele, "stream": False, "think": False, "keep_alive": "30m",
             "options": {"num_ctx": moteur.CONTEXTE, "num_predict": longueur, "temperature": 0.2},
             "messages": [{"role": "user", "content": prompt,
                           "images": [base64.b64encode(i).decode() for i in images]}]}
    if schema:
        corps["format"] = schema
    r = moteur.http.post(moteur.OLLAMA + "/api/chat", json=corps, timeout=(5, 600))
    if r.status_code == 400 and "think" in r.text:
        del corps["think"]
        r = moteur.http.post(moteur.OLLAMA + "/api/chat", json=corps, timeout=(5, 600))
    if not r.ok:
        raise moteur.Erreur("Ollama : " + r.text[:300])
    return r.json().get("message", {}).get("content", "")


def _json(modele, prompt, schema, longueur):
    texte = _ollama(modele, prompt, schema=schema, longueur=longueur)
    try:
        return json.loads(texte)
    except ValueError:            # coupé par num_predict : on garde ce qui est lisible
        return {}


def _schema(**champs):
    return {"type": "object", "properties": champs, "required": list(champs)}


LISTE = {"type": "array", "items": {"type": "string"}}
TEXTE = {"type": "string"}


def documents(dossier):
    """Tous les documents lisibles du dossier et de ses sous-dossiers, sauf _assistant et les
    fichiers écrits à la main pour l'appli."""
    if not dossier or not os.path.isdir(dossier):
        return []
    trouves = []
    for r, ds, fs in os.walk(dossier):
        ds[:] = [d for d in ds if d != moteur.PREPARE and not d.startswith(".")]
        trouves += [os.path.join(r, f) for f in fs if f.lower().endswith(TYPES) and not f.startswith(("~$", "."))
                    and not (r == dossier and f in moteur.A_LA_MAIN)]
        if len(trouves) > MAX_DOCUMENTS:
            break
    return sorted(trouves)


def _empreinte(fichiers):
    return {f: [os.path.getmtime(f), os.path.getsize(f)]
            for f in fichiers}


def a_jour(dossier):
    """Vrai si la préparation correspond aux documents actuels (rien ajouté, changé ni enlevé)."""
    fichiers = documents(dossier)
    if not fichiers:
        return True
    try:
        with open(os.path.join(dossier, moteur.PREPARE, "sources.json"), encoding="utf-8") as f:
            return json.load(f) == _empreinte(fichiers)
    except (OSError, ValueError):
        return False


def extraire(chemin, decrire, nom=None):
    """[(source, texte)] d'un document. decrire(png, source) renvoie la description d'une image."""
    nom = nom or os.path.basename(chemin)
    ext = os.path.splitext(nom)[1].lower()
    if ext == ".pdf":
        import pymupdf
        sortie = []
        with pymupdf.open(chemin) as doc:
            for i, page in enumerate(doc, 1):
                texte = page.get_text().strip()
                if len(texte) < PEU_DE_TEXTE:
                    zoom = min(2.0, 1600 / max(page.rect.width, page.rect.height))
                    png = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
                    texte = (texte + "\n" + decrire(png, "%s p.%d" % (nom, i))).strip()
                sortie.append(("%s p.%d" % (nom, i), texte))
        return sortie
    if ext == ".docx":
        import docx
        d = docx.Document(chemin)
        lignes = [p.text for p in d.paragraphs if p.text.strip()]
        for tableau in d.tables:
            for rangee in tableau.rows:
                lignes.append(" | ".join(c.text.strip() for c in rangee.cells))
        return [(nom, "\n".join(lignes))]
    if ext in (".png", ".jpg", ".jpeg"):
        with open(chemin, "rb") as f:
            return [(nom, decrire(f.read(), nom))]
    with open(chemin, encoding="utf-8", errors="replace") as f:
        return [(nom, f.read())]


def decouper(source, texte, taille=TAILLE):
    """Morceaux d'environ taille caractères, coupés entre deux paragraphes (ou phrases si besoin)."""
    paragraphes = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[A-ZÀ-Ý0-9#•\-])", texte) if p.strip()]
    morceaux, courant = [], ""
    for p in paragraphes:
        while len(p) > taille:               # paragraphe géant : on coupe à la fin d'une phrase
            coupe = p.rfind(". ", 0, taille)
            coupe = coupe + 1 if coupe > taille // 3 else taille
            if courant:
                morceaux.append(courant)
                courant = ""
            morceaux.append(p[:coupe].strip())
            p = p[coupe:].strip()
        if courant and len(courant) + len(p) > taille:
            morceaux.append(courant)
            courant = ""
        courant = (courant + "\n" + p).strip()
    if courant:
        morceaux.append(courant)
    if len(morceaux) == 1:
        return [(source, morceaux[0])]
    return [("%s (partie %d)" % (source, i), m) for i, m in enumerate(morceaux, 1)]


assert decouper("a", "x") == [("a", "x")]
assert [s for s, _ in decouper("a", "un.\n\ndeux.", taille=5)] == ["a (partie 1)", "a (partie 2)"]
assert all(len(m) <= 40 for _, m in decouper("a", "Phrase un. " * 20, taille=40))


def _ecrire(chemin, texte):
    tmp = chemin + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(texte)
    os.replace(tmp, chemin)        # jamais de fichier à moitié écrit si on annule ou si ça plante


def preparer(dossier, modele, langue=None, progres=lambda texte, part: None, annule=None):
    """Lit les documents du dossier et écrit dans dossier/_assistant : fiches_documents.md, resume.txt,
    termes_documents.txt, entrainement.md et sources.json. Ne touche jamais aux documents."""
    annule = annule or threading.Event()
    dossier = os.path.abspath(dossier)
    sujet = os.path.basename(dossier)
    fichiers = documents(dossier)
    if not fichiers:
        raise moteur.Erreur("Aucun document lisible dans %s (PDF, Word, textes ou images)." % dossier)
    if len(fichiers) > MAX_DOCUMENTS:
        raise moteur.Erreur("Plus de %d documents dans %s : choisis un dossier plus petit, avec seulement "
                            "ce qui concerne la discussion." % (MAX_DOCUMENTS, dossier))
    sortie_dossier = os.path.join(dossier, moteur.PREPARE)
    os.makedirs(sortie_dossier, exist_ok=True)

    def decrire(png, source):
        progres("Je regarde %s (plan ou image)…" % source, None)
        return _ollama(modele, DECRIRE, images=[png], longueur=1200)

    morceaux = []
    for i, chemin in enumerate(fichiers):
        if annule.is_set():
            return
        progres("Lecture de %s…" % os.path.basename(chemin), 0.25 * i / len(fichiers))
        try:
            for source, texte in extraire(chemin, decrire, os.path.relpath(chemin, dossier)):
                morceaux += decouper(source, texte) if texte.strip() else []
        except Exception as e:      # un fichier abîmé ne bloque pas les autres
            progres("Impossible de lire %s : %s" % (os.path.basename(chemin), e), None)

    fiches = []
    schema = _schema(titre=TEXTE, mots_fr=LISTE, mots_nl=LISTE, mots_en=LISTE, questions_fr=LISTE,
                     questions_nl=LISTE)
    for i, (source, texte) in enumerate(morceaux):
        if annule.is_set():
            return
        progres("Fiche %d sur %d : %s" % (i + 1, len(morceaux), source), 0.25 + 0.45 * i / len(morceaux))
        d = _json(modele, INDEXER % (sujet, source, texte), schema, 700)
        titre = str(d.get("titre") or source).strip().replace("\n", " ")
        fiches.append("## %s\nBRON: %s\nMots-clés : %s\nQuestions : %s\n%s" % (
            # mots et questions en 3 langues : la question peut venir dans une autre langue que le document
            titre, source, ", ".join(map(str, sum((d.get(k) or [] for k in ("mots_fr", "mots_nl", "mots_en")), []))),
            " / ".join(map(str, (d.get("questions_fr") or []) + (d.get("questions_nl") or []))), texte))
    _ecrire(os.path.join(sortie_dossier, "fiches_documents.md"),
            "# Fiches tirées de documents/ par « Préparer » (refaites à chaque préparation)\n\n"
            + "\n\n".join(fiches) + "\n")

    progres("Résumé du dossier…", 0.72)
    # tout le dossier tient rarement dans le contexte : une part égale de chaque fiche (≤ 30 000 car.)
    part = max(200, min(1200, 30000 // max(1, len(fiches))))
    apercu = "\n".join("- %s (%s) : %s" % (f.split("\n", 1)[0][3:], f.split("\n")[1][6:],
                                           f.split("\n", 4)[4][:part].replace("\n", " ")) for f in fiches)
    contexte = ""
    p = os.path.join(dossier, "contexte.txt")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            contexte = "Mon rôle et le but du meeting : " + f.read().strip() + "\n"
    d = _json(modele, SYNTHESE % (sujet, apercu[:30000], contexte, N_QUESTIONS),
              _schema(resume=TEXTE, role=TEXTE, termes=LISTE, questions=LISTE), 2500)
    if annule.is_set():
        return
    _ecrire(os.path.join(sortie_dossier, "resume.txt"),
            "SUJET : %s\nRésumé du dossier (tiré de mes documents par « Préparer ») :\n%s\n"
            "Pour les détails (noms, chiffres, dates), appuie-toi sur « Mes fiches » quand elles sont dans "
            "le message ; si l'information n'y est pas, dis que je dois vérifier au lieu d'inventer. "
            "Pourquoi un choix a été fait : la raison écrite dans mes documents ; si elle n'y est pas, la "
            "raison habituelle du métier, sans inventer de fait, de chiffre ni de comparaison sur ce projet.\n"
            % (sujet, str(d.get("resume", "")).strip()) + (
                "Mon rôle et le but de la discussion (d'après mes documents) : %s\n" % str(d["role"]).strip()
                if str(d.get("role") or "").strip() else ""))
    _ecrire(os.path.join(sortie_dossier, "termes_documents.txt"),
            "# Vocabulaire tiré des documents par « Préparer »\n"
            + "\n".join(dict.fromkeys(str(x).strip() for x in d.get("termes") or [] if str(x).strip())) + "\n")

    # entraînement : les questions probables avec la réponse que l'appli donnerait en direct
    ancien, moteur.sujet = moteur.sujet, dossier
    try:
        questions = [str(q).strip() for q in d.get("questions") or [] if str(q).strip()][:N_QUESTIONS]
        sortie = []
        for i, q in enumerate(questions):
            if annule.is_set():
                return
            progres("Entraînement %d sur %d : %s" % (i + 1, len(questions), q), 0.75 + 0.25 * i / len(questions))
            rep = "".join(moteur.repondre(modele, [], "[Interlocuteur] " + q, annule, contexte="",
                                          langue=langue))
            sortie.append("## " + q + "\n" + moteur.question_de(rep)[1].strip())
        _ecrire(os.path.join(sortie_dossier, "entrainement.md"),
                "# Questions probables et réponses préparées (pour m'entraîner avant le meeting)\n\n"
                + "\n\n".join(sortie) + "\n")
    finally:
        moteur.sujet = ancien
    _ecrire(os.path.join(sortie_dossier, "sources.json"), json.dumps(_empreinte(fichiers)))   # en dernier
    progres("Prêt : %d documents, %d fiches, %d questions d'entraînement." % (
        len(fichiers), len(fiches), len(questions)), 1.0)


if __name__ == "__main__":
    preparer(sys.argv[1], moteur.MODELE_CONSEILLE, sys.argv[2] if len(sys.argv) > 2 else None,
             progres=lambda t, p: print(("%3d%% " % (p * 100) if p is not None else "     ") + t, flush=True))

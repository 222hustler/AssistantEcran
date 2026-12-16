"""Capture de l'écran et du son, transcription et réponse. Tout tourne en local."""
import base64
import io
import json
import logging
import difflib
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import mss
import numpy as np
import requests
from PIL import Image, ImageDraw

# ---------------------------------------------------------------- Réglages
OLLAMA = "http://127.0.0.1:11434"
import carte
import installation
MODELE_CONSEILLE, WHISPER_GPU, _ = carte.profil()   # selon la mémoire de la carte graphique (carte.py)
PREFERENCES = ("qwen3.5", "gemma4", "qwen3-vl", "qwen2.5vl", "gemma3")
WHISPER_CPU = "small"            # secours si la carte graphique n'est pas utilisable
LANGUE = None            # None = détection automatique, sinon "fr", "en"...
FENETRE = 40            # bouton Question : secondes de son où chercher la question
DEMANDE = ("\n(Je viens d'appuyer sur « Question » : une question vient d'être posée, à l'oral "
           "(dernière phrase) ou ÉCRITE à l'écran (chat, message, document, diapo : regarde la dernière "
           "capture). Une question écrite à l'écran qui n'a pas encore de réponse dans les échanges "
           "précédents passe avant une question entendue qui a déjà eu sa réponse. "
           "Trouve-la et réponds-y. Jamais AUCUNE : "
           "même si la transcription est abîmée, devine la question la plus probable sur le sujet "
           "(mots qui sonnent pareil) et réponds-y.)")
# bouton « Question écran », ou Question alors que rien de neuf n'a été dit : la question est écrite
DEMANDE_ECRAN = ("\n(Je viens d'appuyer sur « Question à l'écran » : la question à traiter est ÉCRITE sur "
                 "la DERNIÈRE capture d'écran (message, chat, document, diapo), pas dans le son. Lis-la "
                 "exactement et réponds-y. Le son ci-dessus et les échanges précédents ne servent que de "
                 "contexte, ne réponds pas à une question entendue. Plusieurs questions affichées : "
                 "réponds à la première qui n'a pas encore de réponse.)")
AUTRES = ("TÂCHE SPÉCIALE, pas de réponse. La transcription automatique de la question est souvent abîmée : "
          "des mots techniques sont remplacés par des mots qui sonnent pareil. Voici ce qui a été entendu et "
          "la question déjà proposée. Donne les 2 AUTRES questions les plus probables que la personne a "
          "réellement posées : même sujet et même forme, seuls les mots douteux changent (un vrai terme "
          "technique qui sonne pareil). Chacune vraiment différente de la question déjà proposée. Écris "
          "exactement 2 lignes, chacune « QUESTION: … », la plus probable d'abord, rien d'autre.\n"
          "Termes fréquents (choisis celui qui sonne comme le mot douteux) : %s\n"
          "Exemple — entendu : « à quoi sert le spanning tri sur mes switchs » ; déjà proposée : « À quoi "
          "sert le tri sur mes switchs ? »\nQUESTION: À quoi sert le Spanning Tree sur mes switchs ?\n"
          "QUESTION: À quoi sert le port security sur mes switchs ?\n\n"
          "Entendu : « %s »\nDéjà proposée : « %s »\n")
IMPOSEE = ("Non, la question était plutôt : « %s ». Réponds à celle-là, même format : ligne QUESTION: "
           "avec cette question, les puces « • », ===, puis la réponse complète.")
N_AUTRES = 2             # questions de rechange préparées après chaque appui sur « Question »
VERIF = "Réponse rapide déjà affichée, À CONTRÔLER :\n<<<\n%s\n>>>\n\nNe réponds pas à la question : contrôle cette réponse comme un examinateur strict, avec mes fiches, le son et l'écran.\nÉtape 1. Écris « CONTRÔLE: » puis une ligne par affirmation technique de la réponse (puces ET texte) : « - <affirmation en 3 à 8 mots> → JUSTE » ou « → FAUX : <la vérité> ». Ajoute une ligne qui dit si la question comprise est bien celle qui a été posée.\nUne affirmation vraie mais incomplète ou peu précise est JUSTE. Seuls comptent comme FAUX : un fait, une commande, un chiffre ou un comportement faux, ou une mauvaise question. Le style, le niveau de détail ou le contexte manquant ne sont jamais FAUX. Avant d'écrire FAUX, relis l'affirmation : si la vérité que tu écrirais dit la même chose, c'est JUSTE.\nÉtape 2. Écris la ligne « VERDICT » puis :\n- si tout est JUSTE : « ✅ Juist » et rien d'autre.\n- sinon : « ⚠ Fout » puis, pour chaque FAUX : « ❌ <ce que j'ai dit de faux, 3 à 8 mots> » et la ligne suivante « 🗣 « <la phrase exacte à dire pour me rattraper, à la première personne, courte et simple, qui commence par « Correctie: » / « Correction : »> » ». Termine par « ✔ » et la bonne réponse complète en 1 à 3 phrases courtes.\nÉcris tout dans la même langue que la réponse rapide.\n"
VOTES = 3                # vérifications rapides : ⚠ seulement si la majorité trouve une faute
# question tapée au clavier : pas de transcription abîmée, la question est exacte
TAPEE = ("\n(Je viens de TAPER cette question au clavier : « %s ». C'est elle qu'il faut traiter, "
         "exactement. Le son et l'écran ne servent que de contexte.)")
# type de discussion (réglages) : une ligne de plus en fin de message, le système reste en cache
TYPES = {
    "Général": "",
    "Entretien d'embauche": "C'est un entretien d'embauche. Question sur mon expérience ou mise en "
        "situation (« parlez-moi d'une fois où… », « comment réagiriez-vous si… ») : méthode STAR, une "
        "puce par étape (situation, tâche, action, résultat chiffré si possible), avec un exemple tiré "
        "de QUI JE SUIS ou de mes fiches. Si l'histoire elle-même n'y est pas écrite, ne l'invente pas : "
        "le cadre connu (employeur, stage, projet) reste, mais ce qui s'est passé va entre [crochets], par "
        "exemple « • Situation : pendant mon stage, [le désaccord avec un collègue] ». Un défaut : un vrai défaut "
        "et ce que je fais pour le corriger.",
    "Réunion de projet": "C'est une réunion de projet. Je réponds comme un collègue qui fait avancer : "
        "ma position, la raison avec les chiffres ou décisions des documents, puis la prochaine étape "
        "(qui fait quoi, pour quand).",
    "Vente ou négociation": "C'est une vente ou une négociation. Face à une objection : je la reconnais, "
        "je réponds avec un bénéfice concret et chiffré, puis je propose l'étape suivante. Je ne cède "
        "jamais sur le prix sans contrepartie.",
    "Cours ou présentation": "C'est une question après un cours ou une présentation : la définition "
        "simple, un exemple concret, puis la limite ou la nuance.",
}
type_discussion = "Général"     # choisi dans les réglages, comme sujet
EVALUER = ("TÂCHE SPÉCIALE, entraînement : ne réponds pas à ma place. On m'a posé cette question :\n"
           "« %s »\n\nRéponse attendue, préparée d'après mes documents :\n%s\n\nCe que j'ai répondu à "
           "l'oral (transcription automatique, parfois abîmée : un mot mal transcrit n'est pas une faute) :\n"
           "%s\n\nNote-moi comme un examinateur exigeant mais juste : le fond (exact, les points "
           "importants, un exemple concret) et la forme (direct, clair, assez court pour être dit). "
           "Rien dit ou hors sujet : 0/10.\nFormat exact, sans titres ni gras :\nNOTE: <0 à 10>/10\n"
           "• ✓ <ce qui était bien> (1 à 3 puces, ou aucune)\n• ✗ <ce qui manquait ou était faux> (1 à 3 "
           "puces)\n🗣 <la meilleure réponse à dire, à la première personne, naturelle, 3 à 6 phrases>\n")
COMPTE_RENDU = ("Voici la transcription automatique d'une discussion, souvent abîmée : devine les mots mal "
                "entendus d'après le sujet. [Moi], c'est moi ; [Interlocuteur], les autres.\n<<<\n%s\n>>>\n\n"
                "Écris le compte rendu, sans gras, avec ces titres exacts, chacun seul sur sa ligne :\n"
                "Résumé\n(3 à 5 phrases)\nDécisions\n• …\nÀ faire pour moi\n• … (avec l'échéance si elle a "
                "été dite)\nÀ faire pour les autres\n• …\nQuestions restées ouvertes\n• …\nSous un titre "
                "sans rien : « • Aucune ». N'invente rien qui n'a pas été dit.\n")
TRANSCRIPTION_MAX = 30000   # caractères (~45 min de réunion) : avec la réponse, ça tient dans CONTEXTE
IMAGES_MAX = 3           # captures envoyées à l'IA (moins = plus rapide)
TAILLE_IMAGE = 1280      # côté le plus long, en pixels
INTERVALLE = 0.8         # secondes entre deux captures
CONTEXTE = 16384         # identique dans precharger() et repondre(), sinon Ollama recharge
ICI = os.path.dirname(os.path.abspath(__file__))
# consigne.txt / moi.txt : tes versions, jamais publiées ; sinon les exemples livrés avec l'appli
CONSIGNE = next(p for p in (os.path.join(ICI, "consigne.txt"), os.path.join(ICI, "consigne.exemple.txt"))
                if os.path.exists(p))      # règles du souffleur, communes à tous les sujets
MOI = os.path.join(ICI, "moi.txt")                # qui je suis (copie moi.exemple.txt et remplis-le)
# Un sujet = n'importe quel dossier. Facultatifs, à sa racine et écrits à la main : sujet.txt (règles),
# contexte.txt (mon rôle), fiches.md, mots_cles.txt. Tout le reste du dossier sont les documents ; ce que
# « Préparer » en tire (résumé, fiches, vocabulaire, entraînement) va dans son sous-dossier _assistant.
SUJETS = os.path.join(ICI, "sujets")
PREPARE = "_assistant"
A_LA_MAIN = ("sujet.txt", "contexte.txt", "fiches.md", "mots_cles.txt")
sujet = None                                      # chemin du dossier choisi dans la fenêtre (None = aucun)
# -------------------------------------------------------------------------

SR = 16000
http = requests.Session()
http.trust_env = False   # jamais de proxy : on ne parle qu'à ce PC


class Erreur(Exception):
    """Erreur à montrer telle quelle à l'utilisateur."""


# ------------------------------------------------------------------ Ollama
def ollama_pret():
    try:
        return http.get(OLLAMA + "/api/version", timeout=2).ok
    except requests.RequestException:
        return False


def demarrer_ollama():
    if ollama_pret():
        return
    exe = installation.ollama_exe()
    if not exe:
        raise Erreur("Ollama est introuvable. Installe-le depuis ollama.com, puis relance.")
    subprocess.Popen([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(40):
        time.sleep(0.5)
        if ollama_pret():
            return
    raise Erreur("Ollama ne démarre pas. Ouvre-le à la main, puis relance.")


def modeles_vision():
    """Modèles installés qui savent lire une image, les meilleurs d'abord."""
    r = http.get(OLLAMA + "/api/tags", timeout=10)
    r.raise_for_status()
    noms = []
    for m in r.json().get("models", []):
        d = http.post(OLLAMA + "/api/show", json={"model": m["name"]}, timeout=10)
        if d.ok and "vision" in d.json().get("capabilities", []):
            noms.append(m["name"])

    def rang(nom):
        return next((i for i, p in enumerate(PREFERENCES) if nom.startswith(p)), len(PREFERENCES))
    return sorted(noms, key=rang)


def precharger(modele):
    """Charge le modèle en mémoire pour que la première réponse soit rapide."""
    r = http.post(OLLAMA + "/api/generate", timeout=600, json={
        "model": modele, "keep_alive": "30m", "options": {"num_ctx": CONTEXTE}})
    if not r.ok:
        raise Erreur("Ollama n'arrive pas à charger %s : %s" % (modele, r.text[:200]))
    garder_consigne(modele)


def garder_consigne(modele):
    """Fait lire la consigne seule à Ollama. qwen3.5 est hybride : llama.cpp ne reprend un début
    de prompt qu'à un point de sauvegarde, créé à la fin de chaque prompt. Sans ce point juste
    après la consigne, chaque réponse relit les ~10 000 tokens (2,8 s au lieu de 1,2 s)."""
    try:
        http.post(OLLAMA + "/api/chat", timeout=(5, 120), json={
            "model": modele, "stream": False, "think": False, "keep_alive": "30m",
            "options": {"num_ctx": CONTEXTE, "num_predict": 1, "temperature": 0.2},
            "messages": [{"role": "system", "content": systeme()}, {"role": "user", "content": "."}]})
    except Exception:
        logging.exception("consigne en cache")


NUMEROTE = re.compile(r"\b(lab|labo|opdracht|oefening|fiche|module|exercice)\s*(\d+)")
VIDES = set("""het een van wat hoe waarom welke wie waar wanneer met voor die dat deze dit
zijn ben bent heb hebt heeft hebben kan kun kunt jij jou jouw mijn ook niet wel als dan maar
nog naar door over bij uit tot ook moet wordt worden gedaan doen doet zou eens even uitleggen
leg verschil tussen precies gebruikt gebruik iets alles echt the and what how why which you
your are was can does les des une est que qui quoi pour dans avec sur pas tes ton ta mon mes
explique comment pourquoi quel quelle entre fait faire vous nous""".split())


def liste_sujets():
    """Les dossiers d'exemple livrés avec l'appli (sujets/)."""
    return sorted(os.path.join(SUJETS, d) for d in os.listdir(SUJETS)
                  if os.path.isdir(os.path.join(SUJETS, d))) if os.path.isdir(SUJETS) else []


def du_sujet(nom):
    """Chemin d'un fichier du sujet choisi (None sans sujet)."""
    if not sujet:
        return None
    base = sujet if os.path.isabs(sujet) else os.path.join(SUJETS, sujet)   # un nom seul = un exemple de sujets/
    return os.path.join(base, nom) if nom in A_LA_MAIN else os.path.join(base, PREPARE, nom)


def termes():
    """Vocabulaire du sujet : un terme par ligne (# = commentaire), les miens d'abord."""
    vus = []
    for nom in ("mots_cles.txt", "termes_documents.txt"):
        p = du_sujet(nom)
        if p and os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                vus += [l.strip() for l in f if l.strip() and not l.startswith("#") and l.strip() not in vus]
    return vus


def mots_cles_whisper():
    """Termes pour Whisper, coupés vers 220 tokens (au-delà il les ignore ou se met à inventer)."""
    texte = ""
    for m in termes():
        if len(texte) + len(m) + 1 > 650:
            break
        texte += " " + m
    return texte.strip() or None


def mots(texte):
    """Mots utiles d'un texte, plus « lab6 » pour « lab 6 » / « labo 6 »."""
    t = texte.lower()
    # 6 premières lettres : « wachtwoord » et « wachtwoorden » comptent pareil
    m = set(w[:6] for w in re.findall(r"[a-zà-ÿ0-9_]+", t) if len(w) > 2 and w not in VIDES)
    m.update(("lab" if a.startswith("lab") else a) + n for a, n in NUMEROTE.findall(t))
    return m


_fiches = [None, []]   # [date du fichier, [(texte, mots du titre, mots)]]
SEUIL_FICHE = 4.5        # note minimale : en dessous, la question n'est pas sur mes exercices


def fiches_pour(texte, n=3, taille=7000):
    """Fiches du sujet (fiches.md) les plus proches du texte (recherche par mots, sans modèle)."""
    chemins = [p for p in (du_sujet("fiches.md"), du_sujet("fiches_documents.md")) if p and os.path.exists(p)]
    if not chemins:
        return ""
    date = [(p, os.path.getmtime(p)) for p in chemins]
    if _fiches[0] != date:        # relu seulement s'il a changé (ou si le sujet a changé)
        blocs = []
        for p in chemins:
            with open(p, encoding="utf-8") as f:
                blocs += ("\n" + f.read()).split("\n## ")[1:]
        # titre = 3 premières lignes : titre, BRON, Mots-clés
        _fiches[:] = [date, [("## " + b.strip(), mots(" ".join(b.split("\n", 3)[:3])), mots(b))
                             for b in blocs]]
    fiches = _fiches[1]
    if not fiches:
        return ""
    df = {}
    for _, _, m in fiches:
        for w in m:
            df[w] = df.get(w, 0) + 1
    q = mots(texte)
    # mot rare = plus de poids ; mot du titre ou des mots-clés = double ; mon travail d'abord
    notes = sorted(((sum(math.log(len(fiches) / df[w]) * (2 if w in titre else 1)
                         for w in q if w in m) * (0.7 if "ANDERE STUDENT" in f[:200] else 1), i)
                    for i, (f, titre, m) in enumerate(fiches)), reverse=True)
    # « lab 4 » nommé : seulement les fiches de ce numéro, sinon le modèle prend la voisine
    numeros = {w for w in q if re.fullmatch(r"(lab|opdracht|oefening|fiche|module|exercice)\d+", w)}
    vises = [x for x in notes if numeros & fiches[x[1]][1]]
    notes = vises or notes
    # petit dossier : même un mot très rare n'atteint pas le seuil, qui suit donc sa taille
    seuil = min(SEUIL_FICHE, 1.5 * math.log(len(fiches)))
    if not notes or notes[0][0] <= 0 or notes[0][0] < seuil:
        return ""
    choix, total, a_moi = [], 0, False
    for note, i in notes[:n]:
        f = fiches[i][0]
        if note < notes[0][0] * 0.5 or total + len(f) > taille:
            break
        if "ANDERE STUDENT" in f[:200]:
            f = "[PAS MON TRAVAIL : fiche d'un autre étudiant, je n'ai pas fait ça moi-même]\n" + f
        else:
            a_moi = True
        choix.append(f)
        total += len(f)
    if a_moi:   # ma fiche suffit : celle de l'autre ne ferait que semer la confusion
        choix = [f for f in choix if not f.startswith("[PAS MON TRAVAIL")]
    else:
        choix.append("(Aucune fiche de MON travail sur ce sujet : si on me demande ce que j'ai fait "
                     "ou résolu, je dis honnêtement que je ne l'ai pas eu ou pas fait moi-même, "
                     "puis j'explique le principe.)")
    return "\n\n".join(choix)


REPONDS_EN = {"fr": "Réponds en français.", "en": "Answer in English.",
              "nl": "Antwoord volledig in het Nederlands, ook de puces (tout en néerlandais). Even "
                    "volledig als anders: elk punt, elk commando, elke oorzaak. Alleen de zinnen zijn "
                    "kort en eenvoudig (A2-B1, max 12 woorden): liever meer korte zinnen."}


def systeme():
    consigne = ""
    # relus à chaque fois : modifiables à chaud
    for nom, titre in ((CONSIGNE, ""), (du_sujet("sujet.txt"), ""), (du_sujet("resume.txt"), ""),
                       (du_sujet("contexte.txt"), "MON RÔLE ET LE BUT DE CETTE DISCUSSION (écrit par moi) :\n"),
                       (MOI, "")):
        if nom and os.path.exists(nom):
            with open(nom, encoding="utf-8") as f:
                texte = f.read().strip()
            if texte:
                consigne += titre + texte + "\n\n"
    return consigne


def repondre(modele, images, texte, annule, penser=False, contexte=None, langue=None, verif=None,
             suite=()):
    """Génère la réponse morceau par morceau. contexte (mode direct) : échanges d'avant."""
    if contexte is not None:   # séparé de la question pour ne pas les mélanger
        texte = ("Échanges précédents (contexte seulement, souvent sans rapport) :\n"
                 + (contexte[-5000:] or "(aucun)")
                 + "\n\nDernière intervention, pas encore traitée :\n"
                 + (texte[-6000:] or "(rien de nouveau entendu, l'écran a changé)"))
    else:
        texte = "Transcription du son :\n" + (texte[-12000:] or "(aucune parole entendue)")
    fiches = fiches_pour(texte[-1500:])   # la fin = la dernière intervention + un peu de contexte
    if fiches:   # dans le message et pas dans le système : le début reste en cache chez Ollama
        texte = ("Mes fiches trouvées pour cette question (BRON: MIJN WERK = mon code, à "
                 "décrire comme le mien ; BRON: ANDERE STUDENT = travail d'un autre étudiant, jamais "
                 "présenté comme le mien) :\n" + fiches + "\n\n" + texte)
    # rappel en fin de message : un modèle de 9B suit mieux ce qu'il lit en dernier
    texte += ("\n\n" + VERIF % verif + REPONDS_EN.get(langue, "Réponds dans la langue de l'interlocuteur.")
              if verif is not None else "\n\nRappel : ligne 1 « QUESTION: … » (« QUESTION: AUCUNE » seulement si c'est évident : en cas de doute, réponds), "
              "puis les puces « • », la ligne ===, puis la réponse complète à la première personne "
              "(je), jamais « tu ». Commande exacte et à jour, aucune option inventée. Commande "
              "destructrice : la première puce commence par ATTENTION / LET OP / WARNING.\n"
              + (TYPES.get(type_discussion, "") + "\n").lstrip()
              + REPONDS_EN.get(langue, "Réponds dans la langue de l'interlocuteur."))
    return _flux({
        "model": modele, "stream": True, "think": penser, "keep_alive": "30m",
        "options": {"num_ctx": CONTEXTE, "num_predict": 6000 if penser else 2000,
                    "temperature": 0.2},
        "messages": [
            {"role": "system", "content": systeme()},
            {"role": "user", "images": [base64.b64encode(i).decode() for i in images],
             "content": texte},
        ] + [{"role": r, "content": c} for r, c in suite],   # même début : Ollama reprend son cache
    }, annule)


def evaluer(modele, question, attendue, dit, annule, langue=None):
    """Entraînement : note sur 10 de ma réponse dite à voix haute, ce qui manque, et mieux à dire."""
    texte = EVALUER % (question, attendue or "(aucune)", dit or "(rien entendu)")
    fiches = fiches_pour(question)
    if fiches:
        texte = "Mes fiches trouvées pour cette question :\n" + fiches + "\n\n" + texte
    texte += (TYPES.get(type_discussion, "") + "\n").lstrip() + REPONDS_EN.get(langue, "Réponds en français.")
    return _flux({"model": modele, "stream": True, "think": False, "keep_alive": "30m",
                  "options": {"num_ctx": CONTEXTE, "num_predict": 900, "temperature": 0.2},
                  "messages": [{"role": "system", "content": systeme()},   # même système : en cache
                               {"role": "user", "content": texte}]}, annule)


def ecrire_compte_rendu(modele, transcription, annule, langue=None):
    """Après l'écoute : résumé, décisions, choses à faire, questions ouvertes."""
    # ponytail: une réunion de plus de ~45 min n'est résumée que sur sa fin ; résumer par morceaux si besoin
    resume = du_sujet("resume.txt")
    sujet = open(resume, encoding="utf-8").read()[:3000] if resume and os.path.exists(resume) else ""
    return _flux({"model": modele, "stream": True, "think": False, "keep_alive": "30m",
                  "options": {"num_ctx": CONTEXTE, "num_predict": 1500, "temperature": 0.2},
                  "messages": [{"role": "system", "content": "Tu écris des comptes rendus de réunion "
                                "clairs, courts et fidèles.\n\n" + (("SUJET :\n" + sujet) if sujet else "")},
                               {"role": "user", "content": COMPTE_RENDU % transcription[-TRANSCRIPTION_MAX:]
                                + REPONDS_EN.get(langue, "Écris dans la langue de la discussion.")}]}, annule)


def _flux(corps, annule):
    """Envoie la demande à Ollama et rend le texte morceau par morceau."""
    r = http.post(OLLAMA + "/api/chat", json=corps, stream=True, timeout=(5, 600))
    if r.status_code == 400 and "think" in r.text:
        del corps["think"]
        r = http.post(OLLAMA + "/api/chat", json=corps, stream=True, timeout=(5, 600))
    with r:
        if not r.ok:
            raise Erreur("Ollama a répondu par une erreur : " + r.text[:300])
        for ligne in r.iter_lines():
            if annule.is_set():
                return
            if not ligne:
                continue
            d = json.loads(ligne)
            if d.get("error"):
                raise Erreur("Ollama : " + d["error"])
            morceau = d.get("message", {}).get("content", "")
            if morceau:
                yield morceau


def autres_questions(modele, entendu, question, langue):
    """Texte brut « QUESTION: … » x2. Même système que repondre() : Ollama garde la consigne en
    cache, et la consigne contient déjà les mots souvent mal entendus."""
    r = http.post(OLLAMA + "/api/chat", timeout=(5, 60), json={
        "model": modele, "stream": False, "think": False, "keep_alive": "30m",
        "options": {"num_ctx": CONTEXTE, "num_predict": 200, "temperature": 0.3, "stop": ["•", "==="]},
        "messages": [{"role": "system", "content": systeme()},
                     {"role": "user", "content": AUTRES % (", ".join(termes()), entendu, question)
                      + REPONDS_EN.get(langue, "Écris dans la langue de l'interlocuteur.")}]})
    if r.status_code == 400 and "think" in r.text:   # même repli que repondre()
        return ""
    r.raise_for_status()
    return r.json().get("message", {}).get("content", "")


def verdict(texte):
    """Partie à montrer d'une vérification : après la ligne VERDICT (le contrôle ligne à ligne reste caché)."""
    return texte.rpartition("VERDICT")[2].strip(" :*\n") if "VERDICT" in texte else texte.strip()


def rien_a_dire(texte):
    """Vrai tant que la réponse n'est que « … » (le modèle juge qu'il n'y a rien à répondre)."""
    return not texte.strip(" \n.…")


QUESTION = re.compile(r"^\W*(?:QUESTION|VRAAG|FRAGE)\s*:\s*(.*)", re.I)
AUCUNE = re.compile(r"^(?:aucune|geen|none|néant|rien)\b|^[\s\-–….]*$", re.I)


def question_de(rep):
    """(question, reste de la réponse). question = None : le modèle n'a pas trouvé de question
    pour moi ; "" : pas de ligne QUESTION, toute la réponse est à montrer."""
    premiere, _, reste = rep.lstrip().partition("\n")
    m = QUESTION.match(premiere)
    if not m:
        return (None, "") if rien_a_dire(rep) else ("", rep)
    q = m.group(1).strip(" *")      # le modèle met parfois **QUESTION:**
    return (None, "") if AUCUNE.match(q) else (q, reste)


def entendu(texte):
    """La dernière intervention, sans la note du bouton Question."""
    return re.sub(r"\s+", " ", re.sub(r"\n\(Je viens de TAPER.*", "", texte, flags=re.S)
                  .replace(DEMANDE, "").replace(DEMANDE_ECRAN, ""))[-500:].strip()


def autres_de(brut, question, n=N_AUTRES):
    """Lignes « question » renvoyées par le modèle → au plus n questions, sans la première."""
    autres, vus = [], {re.sub(r"\W+", " ", question.lower()).strip()}
    for ligne in brut.splitlines():
        ligne = re.sub(r"^\W*\d+[.)]\s*", "", ligne)      # « 1. » / « 2) »
        m = QUESTION.match(ligne)
        q = (m.group(1) if m else re.sub(r"^\W+", "", ligne)).strip(" *\"«»")
        cle = re.sub(r"\W+", " ", q.lower()).strip()      # un seul mot change = vraie autre question
        if ((m or q.endswith("?")) and len(q) > 8 and not AUCUNE.match(q)
                and cle not in vus):
            vus.add(cle)
            autres.append(q)
    return autres[:n]


def meme_question(a, b):
    """Même question reformulée à peine autrement : on garde la réponse déjà affichée."""
    if not a or not b:
        return False
    n = lambda t: re.sub(r"\W+", " ", t.lower()).strip()
    return difflib.SequenceMatcher(None, n(a), n(b)).ratio() > 0.85


assert meme_question("Wat is het fundamentele idee achter een ZPF?", "Wat is het fundamentele idee achter een ZPF")
assert not meme_question("Wat doet deze ACL?", "Wat gebeurt er als ik de permit any weghaal?")
assert question_de("QUESTION: AUCUNE") == (None, "") == question_de("**QUESTION:** geen")
assert question_de("QUESTION: Wat doet dat?\n• a\n===\nb") == ("Wat doet dat?", "• a\n===\nb")
assert question_de("…") == (None, "") and question_de("• a") == ("", "• a")
assert verdict("CONTRÔLE:\n- a → JUSTE\nVERDICT\n✅ Juist\n• a") == "✅ Juist\n• a"
assert verdict("**VERDICT**\n⚠ Fout") == "⚠ Fout" and verdict("✅ ok") == "✅ ok"
assert entendu("[Interlocuteur] a\nb" + DEMANDE) == "[Interlocuteur] a b" == entendu("[Interlocuteur] a b" + TAPEE % "x")
assert DEMANDE not in DEMANDE_ECRAN and DEMANDE not in TAPEE and all(t in TYPES for t in ("Général", type_discussion))
assert autres_de("1. QUESTION: Pourquoi Netmiko ?\n2) « Pourquoi Netmiko ? »\n- Que fait ios_config backup ?\n"
                 "• une puce de réponse.\nQUESTION: AUCUNE",
                 "Pourquoi NETCONF ?") == ["Pourquoi Netmiko ?", "Que fait ios_config backup ?"]
assert autres_de("QUESTION: Pourquoi NETCONF ?", "pourquoi netconf") == []
assert "lab6" in mots("Labo 6 ?") and mots("wachtwoorden") == mots("wachtwoord") and not mots("wat is het")


# ----------------------------------------------------------------- Whisper
def charger_whisper():
    """Whisper sur la carte graphique si possible, sinon sur le processeur."""
    from faster_whisper import WhisperModel
    exe = installation.ollama_exe()
    if exe:   # Ollama livre les DLL CUDA (cublas) qui manquent à faster-whisper
        cuda = os.path.join(os.path.dirname(exe), "lib", "ollama", "cuda_v12")
        if os.path.isdir(cuda):
            os.environ["PATH"] = cuda + os.pathsep + os.environ["PATH"]
    essais = ((WHISPER_GPU, dict(device="cuda", compute_type="int8_float16")),
              (WHISPER_CPU, dict(device="cpu", compute_type="int8")))
    for nom, opt in essais:
        try:
            try:
                w = WhisperModel(nom, local_files_only=True, **opt)
            except Exception:
                w = WhisperModel(nom, **opt)
            list(w.transcribe(np.zeros(SR, np.float32))[0])   # CUDA échoue ici, pas avant
            return w
        except Exception:
            logging.exception("whisper %s %s", nom, opt["device"])
    raise Erreur("La reconnaissance vocale ne se charge pas. Détails dans journal.txt.")


# --------------------------------------------------------------------- Son
def en_16k_mono(brut, canaux, taux):
    a = np.frombuffer(brut, dtype=np.int16).astype(np.float32) / 32768
    a = a[:len(a) // canaux * canaux].reshape(-1, canaux).mean(axis=1)
    if taux == SR or not len(a):
        return a
    pas = taux // SR
    if pas > 1:          # moyenne simple avant de réduire la fréquence
        a = a[:len(a) // pas * pas].reshape(-1, pas).mean(axis=1)
        taux /= pas
    if taux != SR:
        n = int(len(a) * SR / taux)
        a = np.interp(np.arange(n) * taux / SR, np.arange(len(a)), a).astype(np.float32)
    return a


class Piste:
    """Une source audio : le son du PC ou le micro."""

    def __init__(self, nom, canaux, taux):
        self.nom, self.canaux, self.taux = nom, canaux, taux
        self.octets_s = taux * canaux * 2
        self.verrou = threading.Lock()
        self.blocs, self.taille, self.debut, self.dernier = [], 0, 0.0, 0.0
        self.fort = 0.0          # dernier moment où ça parlait (pour savoir si on est coupé)

    def ajouter(self, data):
        if np.abs(np.frombuffer(data, np.int16)).max(initial=0) > 1500:
            self.fort = time.monotonic()
        with self.verrou:
            self.dernier = time.monotonic()
            if not self.blocs:
                self.debut = self.dernier
            self.blocs.append(data)
            self.taille += len(data)

    def prendre(self, fin=False):
        """Renvoie (début, son) quand une phrase semble finie, sinon None."""
        with self.verrou:
            if not self.blocs:
                return None
            duree = self.taille / self.octets_s
            if not fin:
                if duree < 1.5:
                    return None
                if time.monotonic() - self.dernier < 0.45 and duree < 15:
                    n = max(1, int(0.5 * self.octets_s / len(self.blocs[-1])))
                    queue = np.frombuffer(b"".join(self.blocs[-n:]), np.int16)
                    if duree < 2 or np.abs(queue).max(initial=0) > 400:
                        return None
            brut, debut = b"".join(self.blocs), self.debut
            self.blocs, self.taille = [], 0
        return debut, en_16k_mono(brut, self.canaux, self.taux)


class Son:
    """Ouvre les flux audio de Windows (WASAPI loopback pour le son du PC)."""

    def __init__(self, micro):
        import pyaudiowpatch as pa
        self.pa_mod, self.pa = pa, pa.PyAudio()
        self.flux, self.pistes, self.alertes = [], [], []
        try:
            self._ouvrir("Interlocuteur", self.pa.get_default_wasapi_loopback())
        except Exception:
            logging.exception("son du PC")
            self.alertes.append("son du PC indisponible")
        if micro:
            try:
                self._ouvrir("Moi", self.pa.get_default_input_device_info())
            except Exception:
                logging.exception("micro")
                self.alertes.append("micro indisponible")

    def _ouvrir(self, nom, info):
        canaux = max(1, min(int(info["maxInputChannels"]), 8 if nom != "Moi" else 1))
        taux = int(info["defaultSampleRate"])
        piste = Piste(nom, canaux, taux)

        def rappel(data, *_):
            piste.ajouter(data)
            return None, self.pa_mod.paContinue
        self.flux.append(self.pa.open(
            format=self.pa_mod.paInt16, channels=canaux, rate=taux, input=True,
            input_device_index=info["index"], frames_per_buffer=taux // 20,
            stream_callback=rappel))
        self.pistes.append(piste)

    def fermer(self):
        def f():
            try:
                for x in self.flux:
                    x.stop_stream()
                    x.close()
                self.pa.terminate()
            except Exception:
                logging.exception("fermeture audio")
        t = threading.Thread(target=f, daemon=True)
        t.start()
        t.join(1)        # un pilote audio bloqué ne doit pas retarder la réponse


# ------------------------------------------------------------------- Écran
def liste_ecrans():
    with mss.mss() as s:
        return ["Écran %d (%d x %d)" % (i, m["width"], m["height"])
                for i, m in enumerate(s.monitors[1:], 1)]


def griser(im, masque, zone):
    """Grise notre propre fenêtre sur la capture : l'IA ne doit pas se lire elle-même."""
    if masque:
        x, y, w, h = masque
        x, y = x - zone["left"], y - zone["top"]
        ImageDraw.Draw(im).rectangle((x, y, x + w, y + h), fill=(90, 90, 90))
    return im


def capture(ecran, masque=None):
    """Une seule capture de l'écran, en JPEG prêt pour l'IA."""
    with mss.mss() as sct:
        zone = sct.monitors[min(ecran, len(sct.monitors) - 1)]
        g = sct.grab(zone)
        return Captures._jpeg(griser(Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX"), masque, zone))


class Captures:
    """Garde une image à chaque fois que l'écran change vraiment."""

    def __init__(self):
        self.images, self.temps, self.mini = [], [], None
        self.brute, self.change = None, 0.0   # dernière capture, moment du dernier vrai changement

    def ajouter(self, im, force=False):
        self.brute = im          # même un petit changement (texte tapé) doit être vu en direct
        mini = np.asarray(im.convert("L").resize((96, 54), Image.BILINEAR), np.int16)
        if self.mini is not None:
            ecart = np.abs(mini - self.mini)
            if ecart.mean() < 1.0 and ecart.max() < 25:
                if force:          # presque pareil : la plus récente remplace
                    self.images[-1] = self._jpeg(im)
                return
        self.mini = mini
        self.change = time.monotonic()
        self.images.append(self._jpeg(im))
        self.temps.append(self.change)
        if len(self.images) > 80:
            del self.images[1::2], self.temps[1::2]

    @staticmethod
    def _jpeg(im):
        im = im.copy()
        im.thumbnail((TAILLE_IMAGE, TAILLE_IMAGE), Image.LANCZOS)
        b = io.BytesIO()
        im.save(b, "JPEG", quality=88)
        return b.getvalue()

    def choisir(self):
        n = len(self.images)
        if n <= IMAGES_MAX:
            return list(self.images)
        if IMAGES_MAX == 1:
            return [self.images[-1]]
        return [self.images[round(i * (n - 1) / (IMAGES_MAX - 1))] for i in range(IMAGES_MAX)]

    def pendant(self, t0):
        """Mode direct : écran actuel + images prises pendant l'intervention depuis t0.
        Les sous-titres défilent : le mot mal entendu n'est souvent plus à l'écran à la fin."""
        if self.brute is None:
            return []
        # ponytail: lecture sans verrou pendant que _filmer ajoute ; au pire une image décalée
        vues = [im for t, im in list(zip(self.temps, self.images)) if t >= t0 - 1]
        n = min(IMAGES_MAX - 1, len(vues))
        # réparties sur l'intervention, sans prendre la toute dernière (≈ l'écran actuel)
        avant = [vues[int(i * len(vues) / (n + 1))] for i in range(n)] if n else []
        return avant + [self._jpeg(self.brute)]


# ------------------------------------------------------------------ Moteur
class Session:
    def __init__(self, modele, ecran, micro, penser, direct, langue, manuel=False, entrainement=None):
        self.modele, self.ecran, self.micro, self.penser = modele, ecran, micro, penser
        self.entrainement = entrainement   # (question, réponse attendue) : ma réponse dite sera notée
        self.tapee = None                  # question tapée au clavier pendant l'écoute
        self.direct, self.langue = direct or manuel, langue
        self.manuel, self.demande = manuel, threading.Event()   # sur demande : je dis quand il y a une question
        self.sur_ecran = False      # bouton « Question écran » : la question est écrite, pas dite
        self.repondu, self.echanges, self.question = 0, [], None   # mode direct : textes déjà traités, (question, réponse)
        self.stop, self.annule = threading.Event(), threading.Event()
        self.t_stop = 0.0


class Moteur:
    """emettre(type, donnée, session) est appelé depuis des threads de travail."""

    def __init__(self, emettre):
        self.emettre = emettre
        self.whisper, self.verrou = None, threading.Lock()
        self.masque = None       # zone de notre propre fenêtre, à griser

    def charger(self, modele_voulu=None):
        threading.Thread(target=self._charger, args=(modele_voulu,), daemon=True).start()

    def _charger(self, voulu):
        try:
            self.emettre("statut", "Démarrage d'Ollama…", None)
            demarrer_ollama()
            modeles = modeles_vision()
            if not modeles:
                raise Erreur("Aucun modèle installé ne sait lire une image. Ouvre un terminal "
                             "et lance :\n\nollama pull %s\n\npuis relance l'appli." % MODELE_CONSEILLE)
            modele = voulu if voulu in modeles else MODELE_CONSEILLE if MODELE_CONSEILLE in modeles else modeles[0]
            self.emettre("modeles", (modeles, modele), None)
            self.emettre("statut", "Chargement de la reconnaissance vocale "
                         "(environ 500 Mo à télécharger la première fois)…", None)
            self.whisper = charger_whisper()
            self.emettre("statut", "Chargement de %s en mémoire…" % modele, None)
            precharger(modele)
            self.emettre("pret", None, None)
        except Exception as e:
            self._erreur(e, None)

    def changer_modele(self, modele):
        def f():
            try:
                precharger(modele)
                self.emettre("pret", None, None)
            except Exception as e:
                self._erreur(e, None)
        threading.Thread(target=f, daemon=True).start()

    def demarrer(self, modele, ecran, micro, penser=False, direct=False, langue=LANGUE, manuel=False,
                 entrainement=None):
        s = Session(modele, ecran, micro, penser, direct, langue, manuel, entrainement)
        threading.Thread(target=self._session, args=(s,), daemon=True).start()
        return s

    @staticmethod
    def arreter(s):
        s.t_stop = time.monotonic()
        s.stop.set()

    @staticmethod
    def question(s, ecran=False, tapee=None):
        """Bouton « Question » : une question vient d'être posée, réponds-y maintenant.
        ecran : elle est écrite à l'écran (chat, message…), le son n'est que du contexte.
        tapee : je l'ai tapée au clavier."""
        s.sur_ecran, s.tapee = ecran, tapee
        s.demande.set()

    def _seul(self, travail, modele, langue, penser=False):
        """Un travail hors écoute (question tapée, compte rendu), annulable comme une session."""
        s = Session(modele, 1, False, penser, False, langue)

        def f():
            try:
                travail(s)
            except Exception as e:
                if not s.annule.is_set():
                    self._erreur(e, s)
        threading.Thread(target=f, daemon=True).start()
        return s

    def demander(self, question, modele, ecran, penser=False, langue=LANGUE):
        """Question tapée au repos : l'écran actuel et la question, une seule réponse."""
        def travail(s):
            t, premier = time.monotonic(), None
            for m in repondre(modele, [capture(ecran, self.masque)], TAPEE % question, s.annule, penser,
                              langue=langue):
                premier = premier or time.monotonic() - t
                self.emettre("morceau", m, s)
            if not s.annule.is_set():
                if premier is None:
                    raise Erreur("Le modèle n'a rien répondu. Réessaie ou choisis un autre modèle.")
                self.emettre("fini", (0, premier, time.monotonic() - t), s)
        return self._seul(travail, modele, langue, penser)

    def compte_rendu(self, transcription, modele, langue=LANGUE):
        def travail(s):
            for m in ecrire_compte_rendu(modele, transcription, s.annule, langue):
                self.emettre("doc_morceau", m, s)
            if not s.annule.is_set():
                self.emettre("doc_fin", None, s)
        return self._seul(travail, modele, langue)

    @staticmethod
    def annuler(s):
        s.annule.set()
        s.stop.set()

    def _erreur(self, e, s):
        logging.error("erreur", exc_info=e)
        if isinstance(e, requests.ConnectionError):
            e = "Ollama ne répond plus. Vérifie qu'il est ouvert."
        elif not isinstance(e, Erreur):
            e = "%s : %s" % (type(e).__name__, e)
        self.emettre("erreur", str(e), s)

    # -- une session = un enregistrement puis sa réponse
    def _filmer(self, s, captures, erreurs):
        try:
            with mss.mss() as sct:
                zone = sct.monitors[min(s.ecran, len(sct.monitors) - 1)]
                while True:
                    fin = s.stop.is_set()
                    g = sct.grab(zone)
                    im = griser(Image.frombytes("RGB", g.size, g.bgra, "raw", "BGRX"), self.masque, zone)
                    captures.ajouter(im, force=fin)
                    if fin:
                        return
                    s.stop.wait(INTERVALLE)
        except Exception as e:
            erreurs.append(e)

    def _transcrire(self, son, langue):
        if len(son) < SR * 0.3 or np.abs(son).max() < 0.004:
            return ""
        with self.verrou:
            segs, _ = self.whisper.transcribe(   # 5 hypothèses sur GPU : plus juste, ~0,1 s de plus
                son, language=langue, vad_filter=True,
                beam_size=5 if self.whisper.model.device == "cuda" else 1,
                condition_on_previous_text=False,
                # vraie voix flamande via Teams : sans mots-clés, autant de mots justes, 24 inventions
                # en moins (« kubectl google google… ») et 2,7 fois plus vite. Gardés pour fr / en.
                hotwords=mots_cles_whisper() if langue in ("fr", "en") else None)
            texte = " ".join(x.text.strip() for x in segs).strip()
        # les mots-clés font parfois boucler Whisper sur un passage presque muet : « kubectl kubectl kubectl »
        return re.sub(r"\b(\S+)(?:[\s,.]+\1\b){2,}", r"\1", texte, flags=re.I)

    def _session(self, s):
        son = None
        try:
            captures, erreurs, textes = Captures(), [], []
            film = threading.Thread(target=self._filmer, args=(s, captures, erreurs), daemon=True)
            film.start()
            # la consigne a pu changer ou le modèle être déchargé : on la remet en cache pendant l'écoute
            threading.Thread(target=garder_consigne, args=(s.modele,), daemon=True).start()
            try:
                son = Son(s.micro)
                pistes, alertes = son.pistes, son.alertes
            except Exception:
                logging.exception("audio")
                pistes, alertes = [], ["son indisponible"]
            if alertes:
                self.emettre("alerte", ", ".join(alertes), s)

            # Le son est transcrit au fil de l'eau : au stop, il ne reste que la fin.
            autre = next((p for p in pistes if p.nom == "Interlocuteur"), None)
            if s.direct and not autre:
                raise Erreur("Mode direct impossible : le son du PC n'est pas capté.")
            attente, tour = False, None
            vu_ecran = time.monotonic()      # l'écran au démarrage n'est pas une nouveauté
            while not s.stop.wait(0.1):
                for p in pistes:
                    if self._avaler(p, textes, s, False) and p is autre:
                        attente = True
                if not s.direct:
                    continue
                maintenant = time.monotonic()
                if s.demande.is_set():
                    s.demande.clear()
                    for p in pistes:          # la phrase en cours compte aussi, même pas finie
                        self._avaler(p, textes, s, True)
                    if tour:
                        tour.set()
                    fin = len(textes)
                    debut, t0 = self._fenetre(s, textes, maintenant)
                    contexte = "\n".join(["%s\n[Moi] %s" % e for e in s.echanges[-4:]]
                                         + [self._assembler(textes[s.repondu:debut])])
                    self.emettre("entendu", self._assembler(textes), s)
                    # page « réfléchie » : plus de transcription brute autour de la question
                    long = "\n".join(["%s\n[Moi] %s" % e for e in s.echanges[-6:]]
                                     + [self._assembler(textes[max(0, debut - 30):debut])])
                    tapee, s.tapee = s.tapee, None
                    # rien de neuf entendu depuis ma dernière réponse : la question ne peut être qu'écrite
                    ecrite, s.sur_ecran = not tapee and (s.sur_ecran or fin == s.repondu), False
                    # question écrite ou tapée : l'écran actuel seul (plus rapide)
                    images = captures.pendant(math.inf) if ecrite or tapee else captures.pendant(t0)
                    tour = self._tour(s, images, self._assembler(textes[debut:fin])
                                      + (TAPEE % tapee if tapee else DEMANDE_ECRAN if ecrite else DEMANDE),
                                      contexte.strip(), fin, maintenant, force=True, approfondir=long.strip())
                    attente, vu_ecran = False, captures.change
                    continue
                if s.manuel:
                    continue                  # sur demande : jamais de réponse toute seule
                en_cours = tour and not tour.is_set() and not tour.fini
                if en_cours and not tour.visible and not tour.force and autre.fort > tour.t0 + 0.3:
                    tour.set()          # il reparle pendant qu'on décide : on attend la fin de sa phrase
                    en_cours = False
                calme = maintenant - autre.fort > 0.45          # il a fini sa phrase
                # regarder aussi : une question peut apparaître à l'écran sans que personne parle
                ecran = (captures.change > vu_ecran and maintenant - captures.change > 1.5
                         and not en_cours)
                if calme and (attente or ecran):
                    # une réponse affichée va jusqu'au bout : un « ja », un « oké » ne la coupe pas,
                    # seule une vraie nouvelle intervention (6 mots ou plus) la remplace
                    if en_cours and tour.visible and sum(len(t.split()) for _, _, t in textes[tour.fin:]) < 6:
                        continue
                    attente, vu_ecran = False, captures.change
                    if tour:
                        if en_cours and tour.visible:
                            self.emettre("coupe", None, s)
                        tour.set()
                    fin = len(textes)   # ce qui suit s.repondu n'a pas encore eu de réponse
                    debut = max(s.repondu, fin - 4)   # si ça parle sans arrêt : 4 derniers morceaux
                    contexte = "\n".join(["%s\n[Moi] %s" % e for e in s.echanges[-4:]]
                                         + [self._assembler(textes[s.repondu:debut])])
                    self.emettre("entendu", self._assembler(textes), s)
                    t0 = min((t for t, _, _ in textes[debut:fin]), default=captures.change)
                    tour = self._tour(s, captures.pendant(t0), self._assembler(textes[debut:fin]),
                                      contexte.strip(), fin, max(autre.fort, captures.change))
            film.join()
            if s.direct:
                if tour:
                    tour.set()
                if son:
                    son.fermer()
                for p in pistes:      # la toute fin compte pour le compte rendu
                    self._avaler(p, textes, s, True)
                self.emettre("transcription", self._assembler(textes), s)
                self.emettre("fini_direct", None, s)
                return
            self.emettre("capture_finie", None, s)
            if son:
                son.fermer()
            if s.annule.is_set():
                return
            if erreurs:
                raise erreurs[0]
            for p in pistes:
                self._avaler(p, textes, s, True)
            texte = self._assembler(textes)
            self.emettre("entendu", texte, s)
            if s.entrainement:        # ma réponse dite au micro, notée
                dit = self._assembler([t for t in textes if t[1] == "Moi"]) or texte
                for m in evaluer(s.modele, *s.entrainement, dit, s.annule, s.langue):
                    self.emettre("doc_morceau", m, s)
                if not s.annule.is_set():
                    self.emettre("doc_fin", dit, s)
                return
            self.emettre("transcription", texte, s)
            t_texte = time.monotonic() - s.t_stop
            if s.penser:
                self.emettre("statut", "Réflexion en cours…", s)

            premier = None
            for morceau in repondre(s.modele, captures.choisir(), texte, s.annule, s.penser,
                                    langue=s.langue):
                if premier is None:
                    premier = time.monotonic() - s.t_stop
                self.emettre("morceau", morceau, s)
            if not s.annule.is_set():
                if premier is None:
                    raise Erreur("Le modèle n'a rien répondu. Réessaie ou choisis un autre modèle.")
                d = (t_texte, premier, time.monotonic() - s.t_stop)
                logging.warning("mesure %s : texte %.1fs, 1er mot %.1fs, total %.1fs", s.modele, *d)
                self.emettre("fini", d, s)
        except Exception as e:
            if not s.annule.is_set():
                s.stop.set()
                self._erreur(e, s)

    @staticmethod
    def _fenetre(s, textes, maintenant):
        """(début, heure) de la question : les dernières secondes ; rien de neuf = on reprend la fin."""
        fin = len(textes)
        debut = next((i for i in range(s.repondu, fin) if textes[i][0] >= maintenant - FENETRE),
                     max(0, min(s.repondu, fin - 3)))
        return debut, min((t for t, _, _ in textes[debut:fin]), default=maintenant - FENETRE)

    def _tour(self, s, images, texte, contexte, fin, fin_phrase, force=False, approfondir=None):
        """Mode direct : une réponse en fond, annulée (tour.set()) si l'autre reparle.
        Une réponse coupée ne compte pas : sa question sera reprise avec la suite."""
        tour = threading.Event()
        tour.t0, tour.fini, tour.visible, tour.fin = time.monotonic(), False, False, fin
        tour.force = force

        def montrer(rep):
            tour.visible = True
            tour.premier = time.monotonic() - fin_phrase
            self.emettre("nouvelle", None, s)
            self.emettre("morceau", rep, s)

        def f():
            try:
                rep = ""
                tour.premier, tour.doublon = None, False
                for m in repondre(s.modele, images, texte, tour, s.penser, contexte, s.langue):
                    rep += m
                    if tour.visible:
                        self.emettre("morceau", m, s)
                    elif "\n" in rep.lstrip() or len(rep) > 200:   # la ligne QUESTION est lue
                        q = question_de(rep)[0]
                        tour.doublon = not force and meme_question(q, s.question)
                        if (q is None and not force) or tour.doublon:
                            break        # rien de nouveau pour moi : la réponse affichée reste
                        montrer(rep)
                # un doublon ne remplace pas la bonne réponse affichée par un bout vide
                if (not tour.visible and not tour.is_set() and not tour.doublon
                        and (force or question_de(rep)[0] is not None)):
                    montrer(rep)         # réponse d'une seule ligne
                tour.fini = True
                logging.warning("tour %s | 1er mot %.1fs | entendu: %s | réponse: %s",
                                "COUPÉ" if tour.is_set() else "fini" if tour.visible else "AUCUNE",
                                (tour.premier or 0), texte.replace("\n", " "), rep.replace("\n", " "))
                # sans question, le texte reste en attente : une question coupée sera complétée
                if not tour.is_set() and tour.doublon:
                    s.repondu = fin      # déjà répondu : ce texte ne sera plus renvoyé
                if not tour.is_set() and tour.visible:
                    s.repondu = fin
                    q, reste = question_de(rep)
                    s.question = q or s.question
                    s.echanges.append(("[Question] " + q if q else texte,
                                       reste.partition("===")[2].strip() or reste.strip()))
                    self.emettre("fin_tour", (tour.premier, time.monotonic() - fin_phrase), s)
                    if approfondir is not None:   # après la rapide : la carte ne fait qu'une chose à la fois
                        # question lue à l'écran ou tapée : pas mal entendue, pas d'autres questions à deviner
                        autres = self._autres_questions(s, texte, q, tour) if DEMANDE in texte else []
                        if autres:
                            self._autre_reponse(s, images, texte, contexte, rep, autres[0], 0, tour)
                        self._verifier(s, images, texte, approfondir, rep, tour)
                        for i, a in enumerate(autres[1:], 1):
                            self._autre_reponse(s, images, texte, contexte, rep, a, i, tour)
            except Exception as e:
                logging.exception("tour direct")
                if not tour.is_set():
                    self.emettre("statut", "Erreur : %s" % e, s)
        threading.Thread(target=f, daemon=True).start()
        return tour

    def _autres_questions(self, s, texte, question, tour):
        """Les autres questions qu'on a pu me poser, la plus probable d'abord (~0,6 s)."""
        if not question:
            return []
        try:
            autres = autres_de(autres_questions(s.modele, entendu(texte), question, s.langue), question)
        except Exception:     # pas grave : la réponse affichée et la vérification restent
            logging.exception("autres questions")
            return []
        logging.warning("autres questions : %s", autres)
        if autres and not tour.is_set():
            self.emettre("autres", autres, s)
        return autres

    def _autre_reponse(self, s, images, texte, contexte, reponse, question, i, tour):
        for m in repondre(s.modele, images, texte, tour, False, contexte, s.langue,
                          suite=[("assistant", reponse), ("user", IMPOSEE % question)]):
            if tour.is_set():
                return
            self.emettre("autre_morceau", (i, m), s)
        self.emettre("autre_fin", i, s)

    def _verifier(self, s, images, texte, contexte, reponse, tour):
        """Page 2 : contrôle chaque affirmation de la réponse rapide, puis ✅ ou ⚠ + la phrase pour me
        rattraper. Vote à la majorité (2 sur 3) : banc de 18 réponses piégées, 9/9 fautes trouvées
        avec la bonne phrase, 2/9 fausses alertes (5 seule), ~6 s. La réflexion : 47 s et sorties vides."""
        t, votes = time.monotonic(), []
        self.emettre("nouvelle2", None, s)
        texte = texte.replace(DEMANDE, "").replace(DEMANDE_ECRAN, "")   # « réponds-y » contredirait « vérifie »
        while len(votes) < VOTES:
            votes.append(verdict("".join(repondre(s.modele, images, texte, tour, False, contexte, s.langue,
                                                  verif=reponse))))
            if tour.is_set():
                return
            alertes = [v for v in votes if not v.startswith("✅")]
            if max(len(alertes), len(votes) - len(alertes)) * 2 > VOTES:   # majorité atteinte
                break
        rep = alertes[0] if len(alertes) * 2 > len(votes) else next(v for v in votes if v.startswith("✅"))
        self.emettre("morceau2", rep, s)
        if not tour.is_set():
            self.emettre("fin2", (time.monotonic() - t, rep), s)
        logging.warning("vérif %s en %.1fs | votes %s | %s", "COUPÉE" if tour.is_set() else "finie",
                        time.monotonic() - t, "".join("⚠" if v in alertes else "✅" for v in votes),
                        rep.replace("\n", " "))

    def _avaler(self, piste, textes, s, fin):
        if s.annule.is_set():
            return False
        pris = piste.prendre(fin)
        if pris:
            t = self._transcrire(pris[1], s.langue)
            if t:
                textes.append((pris[0], piste.nom, t))
                return True
        return False

    @staticmethod
    def _assembler(textes):
        lignes, avant = [], None
        for _, nom, t in sorted(textes):
            if nom == avant:
                lignes[-1] += " " + t
            else:
                lignes.append("[%s] %s" % (nom, t))
            avant = nom
        return "\n".join(lignes)

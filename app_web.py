"""Fenêtre de l'assistant d'écran en HTML (pywebview + Edge WebView2, tout reste local).
Python garde toute la logique et envoie un seul état à la page (interface/index.html), qui l'affiche.
Sans pywebview, on retombe sur l'ancienne fenêtre tkinter (app.py)."""
import json
import logging
import os
import queue
import re
import threading
import time

import app          # la logique commune (raccourcis, découpage des réponses, réglages) ; règle aussi le DPI
from app import DANGER, LANGUES, MODES, REGLAGES, SANS_SUJET, VIDE, WINDOWS, decouper, ecouter_raccourci
import installation
import moteur
import preparer

try:
    import webview
except ImportError:      # pywebview absent : on lancera l'ancienne fenêtre
    webview = None

TITRE = "Assistant écran"
PAGE = os.path.join(app.ICI, "interface", "index.html")
ETAT_COURT = {"appui": "J'écoute", "auto": "J'écoute · je réponds seul", "arret": "J'enregistre"}
NOTE = re.compile(r"^\W*NOTE\W*(\d+(?:[.,]\d)?)\s*/\s*10.*\n?", re.I | re.M)


def entrainement(chemin):
    """[[question, réponse courte, réponse détaillée]] du fichier entrainement.md d'un dossier préparé."""
    try:
        with open(chemin, encoding="utf-8") as f:
            texte = f.read()
    except OSError:
        return []
    liste = []
    for bloc in texte.split("\n## ")[1:]:
        q, _, rep = bloc.partition("\n")
        court, long = decouper(rep.strip())
        liste.append([q.strip(), court, long if long != court else ""])
    return liste


assert entrainement(__file__) == []


def lire_notes(dossier):
    """{question: dernière note sur 10} des entraînements de ce dossier."""
    try:
        with open(os.path.join(dossier, moteur.PREPARE, "notes.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return {}


def noter(texte):
    """(note sur 10 ou None, texte sans la ligne NOTE) d'une correction d'entraînement."""
    m = NOTE.search(texte)
    return (float(m.group(1).replace(",", ".")), NOTE.sub("", texte, 1).strip()) if m else (None, texte.strip())


assert noter("NOTE: 7/10\n• ✓ clair") == (7.0, "• ✓ clair") and noter("**NOTE :** 6,5 / 10") == (6.5, "")
assert noter("• rien") == (None, "• rien")


class Api:
    """Ce que la page peut appeler : tout passe par la file, traitée par une seule boucle."""
    def __init__(self, file):
        self._file = file          # « _ » : pywebview n'expose pas cet attribut à la page

    def agir(self, nom, arg=None):
        self._file.put(("ui", (nom, arg), None))


class Fenetre:
    def __init__(self):
        self.file = queue.Queue()
        self.moteur = moteur.Moteur(lambda *e: self.file.put(e))
        try:
            with open(REGLAGES, encoding="utf-8") as f:
                r = json.load(f)
        except (OSError, ValueError):
            r = {}
        self.reglages_lus = r
        self.mode = r.get("mode", "appui")
        self.rapide, self.micro, self.penser = r.get("rapide", True), r.get("micro", False), r.get("penser", False)
        self.son = False
        self.langue = r.get("langue", "Français") if r.get("langue") in LANGUES else "Français"
        moteur.type_discussion = r.get("type") if r.get("type") in moteur.TYPES else "Général"
        try:
            self.ecrans = moteur.liste_ecrans()
        except Exception:
            logging.exception("écrans")
            self.ecrans = ["Écran 1"]
        self.ecran = max(0, min(r.get("ecran", 1), len(self.ecrans)) - 1)
        self.modeles, self.modele = [], ""
        self.dossiers = [d for d in r.get("dossiers", moteur.liste_sujets()) if os.path.isdir(d)]
        self.etat, self.session, self.debut, self.statut = "chargement", None, 0, "Chargement…"
        self.touches = {}
        self.fini = False
        self.hwnd = None
        self.dernier = None
        w = webview.screens[0].width if webview.screens else 1600
        self.taille = (400, 560)
        self.fenetre = webview.create_window(
            TITRE, PAGE, js_api=Api(self.file), width=self.taille[0], height=self.taille[1],
            x=w - self.taille[0] - 24, y=60, on_top=True, min_size=(320, 60), background_color="#1b1b1e")
        self.fenetre.events.closing += self.quitter
        webview.start(self.demarrer)

    # ------------------------------------------------------------- Démarrage
    def demarrer(self):
        self.fenetre.events.loaded.wait(15)
        if WINDOWS:
            import ctypes
            self.hwnd = ctypes.windll.user32.FindWindowW(None, TITRE)
            if self.hwnd:            # barre de titre sombre, comme le reste
                ctypes.windll.dwmapi.DwmSetWindowAttribute(self.hwnd, 20, ctypes.byref(ctypes.c_int(1)), 4)
            threading.Thread(target=ecouter_raccourci, args=(self.file,), daemon=True).start()
        self._choisir_sujet(self.reglages_lus.get("sujet"))
        self._verifier_installation()
        while not self.fini:
            try:
                while True:
                    self._traiter(*self.file.get_nowait())
            except queue.Empty:
                pass
            except Exception:
                logging.exception("événement")
            if self.etat == "enregistre":
                self.moteur.masque = self._masque()
            self._pousser()
            time.sleep(0.04)

    def _pousser(self):
        """Envoie l'état à la page, seulement s'il a changé."""
        texte = json.dumps(self._etat_page(), ensure_ascii=False)
        if texte != self.dernier and not self.fini:
            self.dernier = texte
            try:
                self.fenetre.run_js("afficher(%s)" % texte)
            except Exception:
                logging.exception("affichage")

    def _masque(self):
        """Rectangle de notre fenêtre en vrais pixels : grisé sur les captures d'écran."""
        if not self.hwnd:
            return None
        import ctypes
        from ctypes import wintypes
        r = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return (r.left, r.top, r.right - r.left, r.bottom - r.top)

    # ---------------------------------------------------------- Installation
    def _verifier_installation(self, forcer=False):
        """Au premier lancement (ou depuis les réglages) : la liste à cocher. Sinon on charge l'IA."""
        try:
            moteur.demarrer_ollama()
            vision = moteur.modeles_vision()
        except Exception:
            vision = []
        if forcer or installation.il_manque(vision):
            texte, liste = installation.elements(vision)
            self.install = {"carte": texte, "elements": liste, "en_cours": False, "fini": False}
            self.install_reglages = forcer
        else:
            self.moteur.charger(self.reglages_lus.get("modele"))

    def _installer(self):
        self.install["en_cours"] = True
        self.annule_inst = annule = threading.Event()
        signaler = lambda *e: self.file.put(("inst", e, None))

        def f():
            try:
                installation.installer(self.install["elements"], signaler, annule)
            finally:
                self.file.put(("inst_fin", None, None))
        threading.Thread(target=f, daemon=True).start()

    def _fermer_installation(self):
        self.install = None
        if self.install_reglages:      # l'IA tourne déjà : juste rafraîchir la liste des modèles
            try:
                self.modeles = moteur.modeles_vision()
            except Exception:
                logging.exception("modèles")
        else:
            self.statut = "Chargement…"
            self.moteur.charger(self.reglages_lus.get("modele"))

    # ------------------------------------------------------------ État affiché
    def _courante(self):
        return self.autres[self.choix - 1][1] if self.choix else self.reponse

    def _etat_page(self):
        e = {"sujet": os.path.basename(moteur.sujet) if moteur.sujet else SANS_SUJET,
             "sujet_chemin": moteur.sujet,
             "dossiers": [[d, os.path.basename(d), os.path.dirname(d)] for d in self.dossiers],
             "menu_actif": self.etat in ("pret", "chargement"),
             "etat": self.etat, "statut": self.statut, "mode": self.mode,
             "longueur": "court" if self.rapide else "long", "touches": self.touches,
             "compact": self.compact, "install": self.install,
             "entendu": (self.entendu or "(rien entendu pour l'instant)") if self.son else None,
             "reglages": {"langues": list(LANGUES), "langue": self.langue, "ecrans": self.ecrans,
                          "ecran": self.ecran, "modeles": self.modeles, "modele": self.modele,
                          "micro": self.micro, "penser": self.penser, "son": self.son,
                          "types": list(moteur.TYPES), "type": moteur.type_discussion,
                          "verrou": self.etat not in ("pret", "pas_pret")}}
        e["exercice"] = self.exercice is not None
        e["compte_rendu"] = bool(self.transcription) and self.etat == "pret" and not self.doc
        s = int(time.monotonic() - self.debut)
        e["chrono"] = "%d:%02d" % (s // 60, s % 60)
        e["bouton"], e["bouton_inactif"], e["bouton_secondaire"] = {
            "chargement": ("Chargement…", True, False),
            "pas_pret": ("Pas prêt", True, False),
            "pret": ("Enregistrer" if self.mode == "arret" else "Écouter", False, False),
            "enregistre": ("", False, False),
            "arret": ("Analyse…", True, True),
            "reflechit": ("Annuler", False, True),
            "prepare": ("Arrêter la lecture", False, True)}[self.etat]
        if self.etat == "prepare":
            e["progression"], e["lecture"] = self.part_prep, self.lecture
        n = len(self.autres) + 1
        if n > 1:
            prete = not self.choix or self.autres[self.choix - 1][2]
            e["alt"] = "%d/%d%s" % (self.choix + 1, n, "" if prete else " …")
        if self.message:
            e["message"] = self.message
            return e
        if self.doc:          # entraînement noté, compte rendu : un texte à lire tel quel
            e["question"], e["doc"] = self.doc["titre"], self.doc
            return e
        courante = self._courante()
        if self.choix and not courante.strip():
            e["question"] = self.autres[self.choix - 1][0]
        elif courante:
            question, reste = moteur.question_de(courante)
            rapide, complet = decouper(reste)
            texte = rapide if self.rapide else (complet or rapide)    # complet pas encore arrivé
            if DANGER.search(reste) and not re.search(r"ATTENTION|LET OP|WARNING", reste, re.I):
                texte = "⚠ Commande destructrice : vérifie avant de lancer.\n" + texte
            e["question"], e["texte"] = question, texte
            e["en_cours"] = not self.autres[self.choix - 1][2] if self.choix else self.ecrit
            e["retour"] = self.etat == "pret" and bool(self.entr) and not e["en_cours"]
            if question is None and not e["en_cours"]:
                e["message"] = "Rien à répondre pour moi dans ce passage."
            if not self.choix:
                e["verif_etat"], e["verif"] = self.verif_etat, self.verif
        elif moteur.sujet and self.etat != "enregistre":
            p = moteur.du_sujet("entrainement.md")
            cle = (p, os.path.getmtime(p) if p and os.path.exists(p) else 0)
            if cle != self.cle_entr:
                self.cle_entr, self.entr = cle, entrainement(p) if cle[1] else []
                self.notes = lire_notes(moteur.sujet)
            e["entrainement"] = [x + [self.notes.get(x[0])] for x in self.entr]
        if not e.get("texte") and not e.get("entrainement"):
            e["vide"] = VIDE[self.mode].replace("La réponse s'affiche ici.\n\n", "")
        return e

    # --------------------------------------------------------------- Sujets
    def _choisir_sujet(self, dossier):
        if dossier and not os.path.isdir(dossier):
            dossier = None
        if dossier:
            self.dossiers = [dossier] + [d for d in self.dossiers if d != dossier][:7]
        change = dossier != moteur.sujet
        moteur.sujet = dossier
        if self.etat == "pret":
            self._preparer()
        if change and self.etat == "pret" and self.modele:   # remet la consigne en cache tout de suite
            threading.Thread(target=moteur.garder_consigne, args=(self.modele,), daemon=True).start()

    def _parcourir(self):
        def f():
            r = self.fenetre.create_file_dialog(webview.FileDialog.FOLDER, directory=moteur.sujet or os.path.expanduser("~"))
            if r:
                self.file.put(("ui", ("sujet", os.path.abspath(r[0] if isinstance(r, (list, tuple)) else r)), None))
        threading.Thread(target=f, daemon=True).start()

    def _preparer(self, forcer=False):
        """Lit le dossier si des documents ont été ajoutés, changés ou enlevés depuis la dernière fois."""
        dossier = moteur.sujet
        if not dossier or self.etat != "pret" or not (forcer or not preparer.a_jour(dossier)):
            return
        self.annule_prep = annule = threading.Event()
        self.etat, self.part_prep, self.lecture = "prepare", 0, ""
        self.statut = "Lecture du dossier…"
        modele, langue = self.modele, LANGUES.get(self.langue)
        envoyer = lambda *e: self.file.put(("prep",) + e)

        def f():
            try:
                preparer.preparer(dossier, modele, langue, lambda t, p: envoyer((t, p), None), annule)
                envoyer(None, "annulé" if annule.is_set() else "")
            except Exception as e:
                logging.exception("préparation")
                envoyer(None, str(e))
        threading.Thread(target=f, daemon=True).start()

    def _fin_preparation(self, avance, fin):
        if avance:
            texte, part = avance
            if part is not None:
                self.part_prep = part
            self.lecture = texte
            self.statut = "Lecture du dossier · %d %%" % (100 * self.part_prep)
            return
        self.etat = "pret"
        if fin:
            self.statut = "Lecture arrêtée" if fin == "annulé" else "Problème de lecture"
            if fin != "annulé":
                self.message = "Problème pendant la lecture du dossier :\n" + fin
        else:
            self.statut = "Dossier prêt"
            if self.modele:
                threading.Thread(target=moteur.garder_consigne, args=(self.modele,), daemon=True).start()

    # -------------------------------------------------------------- Actions
    def _vider(self):
        self.reponse, self.ecrit, self.message = "", False, ""
        self.autres, self.choix = [], 0
        self.verif_etat, self.verif = "", ""
        self.doc = self.exercice = None

    def bascule(self):
        if self.etat == "prepare":
            self.annule_prep.set()
            self.statut = "J'arrête après l'étape en cours…"
        elif self.etat == "pret":
            self._vider()
            self.entendu, self.transcription = "", ""
            self.etat = "enregistre"
            self.statut = ETAT_COURT[self.mode]
            if self.mode == "arret":   # on ne lit rien pendant l'enregistrement : petite barre
                self._compacter(True)
            self.moteur.masque = self._masque()
            self.debut = time.monotonic()
            self.alerte = ""
            self.session = self.moteur.demarrer(
                self.modele, self.ecran + 1, self.micro, self.penser, self.mode == "auto",
                LANGUES.get(self.langue, "fr"), self.mode == "appui")
        elif self.etat == "enregistre":
            self.moteur.arreter(self.session)
            self.etat, self.statut = "arret", "Analyse…"
        elif self.etat == "reflechit":
            self.moteur.annuler(self.session)
            self.session = None
            self.etat, self.statut = "pret", "Annulé"
            if self.doc and not self.doc["texte"]:
                self.doc = self.exercice = None

    def question(self, ecran=False):
        if self.etat != "enregistre" or not self.session:
            return
        if not self.session.direct:   # mode « Après Stop » : Question = Stop et réponds
            return self.bascule()
        self.moteur.question(self.session, ecran)
        self.statut = "Je lis la question à l'écran…" if ecran else "Je cherche la question…"

    def tapee(self, texte):
        """Question tapée au clavier : pendant l'écoute, avec le son en contexte ; sinon, avec l'écran."""
        texte = (texte or "").strip()
        if not texte:
            return
        if self.etat == "enregistre" and self.session and self.session.direct and self.exercice is None:
            self.moteur.question(self.session, tapee=texte)
            self.statut = "Je réponds à ta question…"
        elif self.etat == "pret" and self.modele:
            self._vider()
            self.moteur.masque = self._masque()
            self.etat, self.statut = "reflechit", "Réponse…"
            self.session = self.moteur.demander(texte, self.modele, self.ecran + 1, self.penser,
                                                LANGUES.get(self.langue))

    def _exercice(self, i):
        """S'entraîner : je dis ma réponse à la question i au micro, l'IA la note sur 10."""
        if self.etat != "pret" or not self.modele or not 0 <= i < len(self.entr):
            return
        q, court, long = self.entr[i]
        self._vider()
        self.exercice = i
        self.doc = {"titre": q, "texte": "", "actions": [],
                    "aide": "Réponds à voix haute, comme en vrai. Appuie sur « J'ai fini » quand c'est fini."}
        self.etat, self.statut, self.debut, self.alerte = "enregistre", "Je t'écoute", time.monotonic(), ""
        self.moteur.masque = self._masque()
        self.session = self.moteur.demarrer(self.modele, self.ecran + 1, True, False, False,
                                            LANGUES.get(self.langue), entrainement=(q, long or court))

    def _compte_rendu(self):
        if self.etat != "pret" or not self.transcription or not self.modele:
            return
        self._vider()
        self.doc = {"titre": "Compte rendu", "texte": "", "actions": [], "en_cours": True}
        self.etat, self.statut = "reflechit", "J'écris le compte rendu…"
        self.session = self.moteur.compte_rendu(self.transcription, self.modele, LANGUES.get(self.langue))

    def _fin_doc(self, dit):
        """Fin d'un entraînement (dit = ce que j'ai répondu) ou d'un compte rendu (dit = None)."""
        d = self.doc
        d["en_cours"] = False
        self.session, self.etat = None, "pret"
        if self.exercice is not None:
            i = self.exercice
            note, d["texte"] = noter(d["texte"])
            d["note"] = None if note is None else ("%g/10" % note).replace(".", ",")
            d["aide"] = "Ce que j'ai entendu : " + (dit or "(rien)")
            d["actions"] = [["exercice", i, "Réessayer"]] + (
                [["exercice", i + 1, "Question suivante"]] if i + 1 < len(self.entr) else []) + [
                ["fermer", None, "Toutes les questions"]]
            self.statut = "Note : " + d["note"] if note is not None else "Corrigé"
            if note is not None and moteur.sujet:
                self.notes[d["titre"]] = note
                self._ecrire(os.path.join(moteur.sujet, moteur.PREPARE, "notes.json"),
                             json.dumps(self.notes, ensure_ascii=False, indent=1))
            return
        quand = time.strftime("%Y-%m-%d %Hh%M")
        dossier = os.path.join(moteur.sujet, moteur.PREPARE) if moteur.sujet else app.ICI
        chemin = os.path.join(dossier, "comptes_rendus", quand + ".md")
        ok = self._ecrire(chemin, "# Compte rendu du %s\n\n%s\n\n## Transcription\n\n%s\n"
                          % (quand, d["texte"].strip(), self.transcription))
        d["actions"] = ([["ouvrir_fichier", chemin, "Ouvrir le fichier"]] if ok else []) + [["fermer", None, "Fermer"]]
        self.statut = "Compte rendu enregistré" if ok else "Compte rendu non enregistré"

    @staticmethod
    def _ecrire(chemin, texte):
        try:
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(texte)
            return True
        except OSError:
            logging.exception("écriture %s", chemin)
            return False

    def _choisir(self, d):
        """‹ › / F7 : passe à une autre question possible (déjà préparée en fond) ou y revient."""
        if self.autres:
            self.choix = (self.choix + d) % (len(self.autres) + 1)

    def _compacter(self, oui):
        """« Après Stop » : petite barre pendant l'enregistrement, pour ne pas cacher l'écran."""
        if oui == self.compact:
            return
        self.compact = oui
        if oui:
            self.taille = (self.fenetre.width, self.fenetre.height)
            self.fenetre.resize(380, 100)   # barre de titre + une rangée de boutons
        else:
            self.fenetre.resize(*self.taille)

    def _ui(self, nom, arg):
        libre = self.etat in ("pret", "pas_pret")
        if nom.startswith("inst_"):
            i = self.install
            if nom == "inst_ouvrir" and not i and libre:
                self._verifier_installation(forcer=True)
            elif i and nom == "inst_cocher" and not i["en_cours"]:
                for e in i["elements"]:
                    if e["id"] == arg[0] and not e.get("obligatoire"):
                        e["coche"] = bool(arg[1])
            elif i and nom == "inst_lancer" and not i["en_cours"]:
                self._installer()
            elif i and nom == "inst_fermer" and not i["en_cours"]:
                self._fermer_installation()
            return
        if nom == "bascule":
            self.bascule()
        elif nom == "question":
            self.question()
        elif nom == "ecran":
            self.question(True)
        elif nom == "autre":
            self._choisir(arg)
        elif nom == "longueur":
            self.rapide = arg == "court"
        elif nom == "son":
            self.son = bool(arg)
        elif nom == "tapee":
            self.tapee(arg)
        elif nom == "exercice":
            self._exercice(int(arg))
        elif nom == "compte_rendu":
            self._compte_rendu()
        elif nom == "fermer" and self.etat == "pret":
            self._vider()              # retour aux questions d'entraînement
        elif nom == "ouvrir_fichier" and arg and os.path.exists(arg):
            os.startfile(arg)
        elif nom == "sujet" and self.etat in ("pret", "chargement"):
            self.message = ""
            self._choisir_sujet(arg)
        elif nom == "parcourir" and self.etat in ("pret", "chargement"):
            self._parcourir()
        elif nom == "ouvrir" and moteur.sujet:
            os.startfile(moteur.sujet)
        elif nom == "relire":
            self._preparer(forcer=True)
        elif not libre:
            return                     # réglages figés pendant l'écoute
        elif nom == "mode" and arg in dict(MODES):
            self.mode = arg
        elif nom == "langue" and arg in LANGUES:
            self.langue = arg
        elif nom == "type" and arg in moteur.TYPES:
            moteur.type_discussion = arg
        elif nom == "ecran_choix":
            self.ecran = int(arg)
        elif nom == "micro":
            self.micro = bool(arg)
        elif nom == "penser":
            self.penser = bool(arg)
        elif nom == "modele" and arg and arg != self.modele:
            self.modele, self.etat, self.statut = arg, "chargement", "Chargement de %s…" % arg
            self.moteur.changer_modele(arg)

    def quitter(self):
        self.fini = True
        if self.annule_inst:
            self.annule_inst.set()
        if self.session:
            self.moteur.annuler(self.session)
        if self.modele:
            try:
                with open(REGLAGES, "w", encoding="utf-8") as f:
                    json.dump({"modele": self.modele, "micro": self.micro, "ecran": self.ecran + 1,
                               "penser": self.penser, "mode": self.mode, "langue": self.langue,
                               "rapide": self.rapide, "sujet": moteur.sujet, "dossiers": self.dossiers,
                               "type": moteur.type_discussion}, f)
            except OSError:
                logging.exception("réglages")

    # ----------------------------------------------------------- Événements
    def _traiter(self, genre, d, session):
        if genre == "ui":
            return self._ui(*d)
        if genre == "prep":
            return self._fin_preparation(d, session)
        if genre == "inst" and self.install:
            for e in self.install["elements"]:
                if e["id"] == d[0]:
                    e["progression"], e["etat"], e["message"] = d[1], d[2], d[3]
            return
        if genre == "inst_fin" and self.install:
            self.install["en_cours"] = False
            el = self.install["elements"]
            self.install["fini"] = not any(e["coche"] and e["etat"] != "installe" for e in el)
            return
        if session is not None and session is not self.session:
            return               # reste d'un enregistrement annulé
        if genre == "statut":
            self.statut = d
        elif genre == "modeles":
            self.modeles, self.modele = list(d[0]), d[1]
        elif genre == "pret":
            self.etat, self.statut = "pret", "Prêt"
            self._preparer()          # dossier choisi avant que le modèle soit prêt
        elif genre == "raccourci":
            noms = dict(zip(("ecouter", "longueur", "question", "autre", "ecran"), d))
            self.touches = {k: v for k, v in noms.items() if v}
        elif genre == "bascule":
            self.bascule()
        elif genre == "mode":
            self.rapide = not self.rapide
        elif genre == "question":
            self.question()
        elif genre == "ecran":
            self.question(True)
        elif genre == "autre":
            self._choisir(1)
        elif genre == "alerte":
            self.alerte = " (%s)" % d
        elif genre == "capture_finie":
            self._compacter(False)
            self.etat = "reflechit"
            self.statut = ("Je corrige ta réponse…" if self.exercice is not None else "Analyse en cours…") + self.alerte
        elif genre == "transcription":
            self.transcription = d if len(d.split()) >= 30 else ""   # assez pour un compte rendu
        elif genre == "doc_morceau" and self.doc:
            self.doc["texte"] += d
            self.doc["en_cours"], self.doc["aide"] = True, ""
        elif genre == "doc_fin" and self.doc:
            self._fin_doc(d)
        elif genre == "entendu":
            self.entendu = d or "(aucune parole entendue)"
        elif genre == "nouvelle":
            self._vider()
            self.ecrit = True
            self.statut = "Réponse…"
        elif genre == "morceau":
            self.reponse += d
        elif genre == "autres":
            self.autres = [[q, "", False] for q in d]
        elif genre == "autre_morceau":
            if d[0] < len(self.autres):
                self.autres[d[0]][1] += d[1]
        elif genre == "autre_fin":
            if d < len(self.autres):
                self.autres[d][2] = True
        elif genre == "nouvelle2":
            self.verif_etat, self.verif = "encours", ""
        elif genre == "morceau2":
            pass                       # la vérification s'affiche quand elle est finie
        elif genre == "fin2":
            douteux = d[1].lstrip().startswith("⚠")
            self.verif_etat, self.verif = ("faux" if douteux else "ok"), d[1]
        elif genre == "coupe":
            self.reponse += " …"
            self.ecrit = False
            self.statut = "Coupé · j'écoute la suite"
        elif genre == "fin_tour":
            self.ecrit = False
            self.statut = ("Réponse en %.1f s · j'écoute" % d[0]).replace(".", ",")
        elif genre == "fini_direct":
            self.session, self.ecrit = None, False
            self.etat, self.statut = "pret", "Écoute arrêtée" + self.alerte
        elif genre == "fini":
            self.session, self.ecrit = None, False
            self.etat = "pret"
            self.statut = ("Réponse en %.1f s" % d[1]).replace(".", ",") + self.alerte
        elif genre == "erreur":
            self._compacter(False)
            self.message, self.ecrit = d, False
            self.doc = self.exercice = None
            if session is None and self.etat == "chargement":
                self.etat, self.statut = "pas_pret", "Problème au chargement"
            else:
                self.session = None
                self.etat, self.statut = "pret", "Erreur"

    autres = ()        # [question, réponse, finie] des autres questions possibles
    choix = 0          # 0 = la question la plus probable, i = autres[i - 1]
    reponse = message = verif_etat = verif = entendu = lecture = alerte = transcription = ""
    doc = exercice = None      # doc : {titre, texte, aide, note, actions, en_cours} ; exercice : n° de la question
    notes = {}
    ecrit = compact = False
    part_prep = 0
    cle_entr, entr = None, []
    install, install_reglages, annule_inst = None, False, None


if __name__ == "__main__":
    try:
        Fenetre() if webview else app.App().r.mainloop()
    except Exception:
        logging.exception("arrêt")
        raise

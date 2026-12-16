"""Fenêtre de l'assistant d'écran."""
import json
import logging
import os
import queue
import re
import sys
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
logging.basicConfig(filename=os.path.join(ICI, "journal.txt"), filemode="w", encoding="utf-8",
                    level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
WINDOWS = sys.platform == "win32"
if WINDOWS:                      # avant toute fenêtre : coordonnées en vrais pixels
    import ctypes
    from ctypes import wintypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass

import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

import moteur
import preparer

RACCOURCIS = (("Ctrl+Alt+R", 0x0003, ord("R")), ("Ctrl+Alt+Q", 0x0003, ord("Q")),
              ("F9", 0, 0x78))   # le premier libre ; un autre programme peut déjà en tenir un
RACCOURCIS_MODE = (("Ctrl+Alt+W", 0x0003, ord("W")), ("F10", 0, 0x79))   # Rapide <-> Complet
RACCOURCIS_QUESTION = (("F8", 0, 0x77), ("Ctrl+Alt+E", 0x0003, ord("E")))  # « une question vient d'être posée »
RACCOURCIS_AUTRE = (("F7", 0, 0x76), ("Ctrl+Alt+D", 0x0003, ord("D")))   # autre question possible
RACCOURCIS_ECRAN = (("F6", 0, 0x75), ("Ctrl+Alt+S", 0x0003, ord("S")))   # question écrite à l'écran
REGLAGES = os.path.join(ICI, "reglages.json")
# Palette sombre (contrastes WCAG calculés) : texte 12.8:1 et secondaire 5.4:1 sur CARTE, blanc 4.7:1 sur ACCENT.
FOND, CARTE, CHAMP, SELECTION = "#1c1c1e", "#2c2c2e", "#3a3a3c", "#48484a"
TEXTE, DOUX, INACTIF = "#f5f5f7", "#a1a1a6", "#6e6e73"
ACCENT, ROUGE, ORANGE, VERT = "#0a72e0", "#ff6961", "#ff9f0a", "#30d158"
ATTENTE = ("Après chaque réponse demandée avec Question, je vérifie ici qu'elle répond bien à la "
           "question posée et que tout est exact.")
MODES = (("appui", "Sur demande"), ("auto", "Tout seul"), ("arret", "Après Stop"))
EXPLIQUE_MODE = {"appui": "J'écoute en continu et je réponds quand tu appuies sur Question.",
                 "auto": "Je réponds tout seul dès que l'autre a fini sa phrase.",
                 "arret": "J'enregistre, puis je réponds à tout quand tu arrêtes."}
AIDE_MODE = {"appui": "J'écoute. Appuie sur Question%s dès qu'on te pose une question.",
             "auto": "J'écoute. Je réponds tout seul dès que l'autre a fini sa phrase%s.",
             "arret": "J'enregistre. Stop ou Répondre%s pour avoir la réponse."}
LANGUES = {"Français": "fr", "Néerlandais": "nl", "Anglais": "en", "Détection auto": None}
SANS_SUJET = "Aucun sujet"
VIDE = {"appui": "La réponse s'affiche ici.\n\nLance l'écoute, puis appuie sur Question dès qu'on te pose une "
                 "question. Si la question est écrite à l'écran, appuie sur Écran.",
        "auto": "La réponse s'affiche ici.\n\nLance l'écoute : je réponds tout seul dès que l'autre a fini "
                "sa phrase.",
        "arret": "La réponse s'affiche ici.\n\nLance l'enregistrement, puis arrête-le : je réponds à tout ce "
                 "qui a été dit."}
# Icônes de Windows (police Segoe Fluent Icons) : même trait partout, à la place des emojis.
ICONE = {"reglages": "", "bas": "", "gauche": "", "droite": ""}
K, POLICE, SEMI, ICONES = 1.0, "Segoe UI", "Segoe UI", None


def px(v):
    return int(v * K)


def preparer_style(r):
    """Polices du système, échelle d'écran, et listes ttk en sombre."""
    global K, POLICE, SEMI, ICONES
    K = r.winfo_fpixels("1i") / 96
    familles = set(tkfont.families(r))
    choix = lambda *noms: next((n for n in noms if n in familles), None)
    POLICE = choix("Segoe UI Variable Text", "Segoe UI", "DejaVu Sans") or "TkDefaultFont"
    SEMI = choix("Segoe UI Variable Text Semibold", "Segoe UI Semibold") or POLICE
    ICONES = choix("Segoe Fluent Icons", "Segoe MDL2 Assets")
    s = ttk.Style(r)
    s.theme_use("clam")
    s.configure("TCombobox", fieldbackground=CHAMP, background=CHAMP, foreground=TEXTE, arrowcolor=DOUX,
                bordercolor=CHAMP, lightcolor=CHAMP, darkcolor=CHAMP, insertcolor=TEXTE,
                selectbackground=CHAMP, selectforeground=TEXTE, padding=(px(6), px(3)))
    s.map("TCombobox", fieldbackground=[("disabled", CARTE), ("readonly", CHAMP)],
          foreground=[("disabled", INACTIF)], arrowcolor=[("disabled", INACTIF)],
          background=[("active", SELECTION), ("disabled", CARTE)])
    s.configure("Horizontal.TProgressbar", troughcolor=CARTE, background=ACCENT, bordercolor=FOND,
                lightcolor=ACCENT, darkcolor=ACCENT, thickness=px(6))
    for cle, val in (("background", CHAMP), ("foreground", TEXTE), ("selectBackground", ACCENT),
                     ("selectForeground", "#ffffff"), ("font", (POLICE, 10))):
        r.option_add("*TCombobox*Listbox." + cle, val)


def icone(nom, secours):
    return (ICONE[nom], ICONES) if ICONES else (secours, POLICE)


class Bouton(tk.Frame):
    """Bouton plat : survol, appui, désactivé, focus clavier, et le raccourci en gris à droite."""
    ROLES = {  # fond, survol, appui, texte, raccourci
        "accent": (ACCENT, "#1a80ee", "#0862c4", "#ffffff", "#d3e4fb"),
        "normal": (CARTE, CHAMP, SELECTION, TEXTE, DOUX),
        "stop": (CARTE, CHAMP, SELECTION, ROUGE, DOUX),
        "nu": (None, CHAMP, SELECTION, DOUX, DOUX),
    }

    def __init__(self, parent, texte, commande, role="normal", touche="", taille=10, police=None,
                 pad=(12, 6)):
        self.fond_parent = parent.cget("bg")
        tk.Frame.__init__(self, parent, cursor="hand2", takefocus=1, highlightthickness=px(2),
                          highlightcolor=ACCENT, highlightbackground=self.fond_parent)
        self.commande, self.role, self.actif, self.dessus, self.presse = commande, role, True, False, False
        self.l = tk.Label(self, text=texte, font=(police or SEMI, taille), padx=px(pad[0]), pady=px(pad[1]))
        self.l.pack(side="left", fill="both", expand=True)
        self.k = tk.Label(self, text=touche, font=(POLICE, max(8, taille - 1)))
        self.pad = pad
        if touche:
            self.k.pack(side="right", padx=(0, px(pad[0])))
        for w in (self, self.l, self.k):
            w.bind("<Enter>", lambda e: self._survol(True))
            w.bind("<Leave>", lambda e: self.after(1, self._survol, None))
            w.bind("<ButtonPress-1>", self._appui)
            w.bind("<ButtonRelease-1>", self._relache)
        for touche_clavier in ("<Return>", "<space>"):
            self.bind(touche_clavier, lambda e: self.actif and self.commande())
        self._peindre()

    def _dedans(self):
        try:
            return self.winfo_containing(*self.winfo_pointerxy()) in (self, self.l, self.k)
        except (KeyError, tk.TclError):
            return False

    def _survol(self, oui):
        self.dessus = self._dedans() if oui is None else oui
        self._peindre()

    def _appui(self, _):
        self.presse = True
        self._peindre()

    def _relache(self, _):
        self.presse = False
        self._peindre()
        if self.actif and self._dedans():
            self.commande()

    def _peindre(self):
        fond, survol, appui, texte, doux = self.ROLES[self.role]
        fond = fond or self.fond_parent
        if not self.actif:
            fond = self.fond_parent if self.role == "nu" else CARTE
            texte = doux = INACTIF
        elif self.presse:
            fond = appui
        elif self.dessus:
            fond = survol
            texte = TEXTE if self.role == "nu" else texte
        for w, fg in ((self, None), (self.l, texte), (self.k, doux)):
            w.configure(bg=fond, **({"fg": fg} if fg else {}))
        self.configure(cursor="hand2" if self.actif else "arrow")

    def regler(self, texte=None, touche=None, role=None, actif=None):
        if texte is not None:
            self.l.configure(text=texte)
        if touche is not None:
            self.k.configure(text=touche)
            if touche and not self.k.winfo_manager():
                self.k.pack(side="right", padx=(0, px(self.pad[0])))
            elif not touche:
                self.k.pack_forget()
        if role is not None:
            self.role = role
        if actif is not None:
            self.actif = actif
        self._peindre()


class Segments(tk.Frame):
    """Contrôle segmenté : un seul choix parmi quelques options proches."""

    def __init__(self, parent, options, commande, taille=9):
        tk.Frame.__init__(self, parent, bg=CARTE, padx=px(2), pady=px(2))
        self.commande, self.choix, self.actif, self.couleurs, self.l = commande, None, True, {}, {}
        for cle, texte in options:
            l = tk.Label(self, text=texte, font=(SEMI, taille), padx=px(10), pady=px(3), cursor="hand2")
            l.pack(side="left", fill="both", expand=True)
            l.bind("<ButtonRelease-1>", lambda e, c=cle: self.actif and self.commande(c))
            self.l[cle] = l
        self._peindre()

    def choisir(self, cle):
        self.choix = cle
        self._peindre()

    def nommer(self, cle, texte, couleur=None):
        self.l[cle].configure(text=texte)
        self.couleurs[cle] = couleur
        self._peindre()

    def activer(self, oui):
        self.actif = oui
        self._peindre()

    def _peindre(self):
        for cle, l in self.l.items():
            choisi = cle == self.choix
            fg = (self.couleurs.get(cle) or (TEXTE if choisi else DOUX)) if self.actif else INACTIF
            l.configure(bg=SELECTION if choisi else CARTE, fg=fg, cursor="hand2" if self.actif else "arrow")


class Interrupteur(tk.Frame):
    """Ligne « texte ……… (interrupteur) » pour un réglage oui/non."""

    def __init__(self, parent, texte, var, commande=None):
        fond = parent.cget("bg")
        tk.Frame.__init__(self, parent, bg=fond, cursor="hand2")
        self.var, self.commande = var, commande
        l = tk.Label(self, text=texte, bg=fond, fg=TEXTE, font=(POLICE, 10), anchor="w")
        l.pack(side="left", fill="x", expand=True)
        self.c = tk.Canvas(self, width=px(36), height=px(20), bg=fond, highlightthickness=0)
        self.c.pack(side="right")
        for w in (self, l, self.c):
            w.bind("<ButtonRelease-1>", self._basculer)
        var.trace_add("write", lambda *_: self._peindre())
        self._peindre()

    def _basculer(self, _):
        self.var.set(not self.var.get())
        if self.commande:
            self.commande()

    def _peindre(self):
        c, w, h, oui = self.c, px(36), px(20), self.var.get()
        c.delete("all")
        couleur = ACCENT if oui else SELECTION
        c.create_oval(0, 0, h, h, fill=couleur, outline=couleur)
        c.create_oval(w - h, 0, w, h, fill=couleur, outline=couleur)
        c.create_rectangle(h / 2, 0, w - h / 2, h, fill=couleur, outline=couleur)
        x = w - h + px(2) if oui else px(2)
        c.create_oval(x, px(2), x + h - px(4), h - px(2), fill="#ffffff", outline="#ffffff")


# le modèle oublie parfois l'avertissement : l'appli l'ajoute elle-même
DANGER = re.compile(r"\b(delete|prune|destroy|drop|truncate|mkfs)\b|rm -rf|reset --hard|--force|dd if=",
                    re.I)


def decouper(rep):
    """(points rapides, texte complet). Sans « === », les lignes « • » du début font les points."""
    rapide, sep, complet = rep.partition("===")
    if not sep:
        lignes = rep.strip().split("\n")
        n = next((i for i, l in enumerate(lignes) if l.strip() and not l.lstrip().startswith("•")),
                 len(lignes))
        rapide, complet = "\n".join(lignes[:n]), "\n".join(lignes[n:])
        if not rapide.strip():           # aucune puce : tout le texte dans les deux modes
            return rep.strip(), rep.strip()
    return rapide.rstrip("= \n").strip(), complet.strip(" =\n")   # « == » : séparateur pas fini


assert decouper("• a\n• b\n===\nTexte.") == ("• a\n• b", "Texte.")
assert decouper("• a\n• b\n\nTexte.") == ("• a\n• b", "Texte.")
assert decouper("Juste du texte.") == ("Juste du texte.", "Juste du texte.")
assert decouper("• a\n==") == ("• a", "")


def ecouter_raccourci(file):
    """Raccourci global Windows, actif même quand une autre appli est devant."""
    u = ctypes.windll.user32
    noms = [next((n for n, mod, vk in liste if u.RegisterHotKey(None, i, mod | 0x4000, vk)), None)
            for i, liste in ((1, RACCOURCIS), (2, RACCOURCIS_MODE), (3, RACCOURCIS_QUESTION),
                             (4, RACCOURCIS_AUTRE), (5, RACCOURCIS_ECRAN))]
    file.put(("raccourci", noms, None))
    msg = wintypes.MSG()
    while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
        if msg.message == 0x0312:
            file.put(({1: "bascule", 2: "mode", 4: "autre", 5: "ecran"}.get(msg.wParam, "question"), None, None))


class App:
    def __init__(self):
        self.file = queue.Queue()
        self.moteur = moteur.Moteur(lambda *e: self.file.put(e))
        self.etat, self.session, self.debut = "chargement", None, 0
        try:
            with open(REGLAGES, encoding="utf-8") as f:
                self.reglages = json.load(f)
        except (OSError, ValueError):
            self.reglages = {}
        self._construire()
        if WINDOWS:
            threading.Thread(target=ecouter_raccourci, args=(self.file,), daemon=True).start()
        self.moteur.charger(self.reglages.get("modele"))
        self._boucle()

    # ------------------------------------------------------------ Interface
    def _construire(self):
        r = self.r = tk.Tk()
        r.title("Assistant écran")
        r.configure(bg=FOND)
        r.attributes("-topmost", True)
        preparer_style(r)
        self.grand = "%dx%d" % (px(460), px(700))
        r.geometry("%s+%d+%d" % (self.grand, r.winfo_screenwidth() - px(480), px(60)))
        r.minsize(px(380), px(420))
        r.protocol("WM_DELETE_WINDOW", self.quitter)
        ancien = "appui" if self.reglages.get("manuel") else "auto" if self.reglages.get("direct") else "arret"
        self.mode = self.reglages.get("mode", ancien if "direct" in self.reglages else "appui")
        self.v_rapide = tk.BooleanVar(value=self.reglages.get("rapide", True))
        self.v_micro = tk.BooleanVar(value=self.reglages.get("micro", False))
        self.v_son = tk.BooleanVar(value=False)
        self.v_penser = tk.BooleanVar(value=self.reglages.get("penser", False))
        self.v_modele = tk.StringVar()
        self.v_sujet = tk.StringVar(value=SANS_SUJET)

        # Barre du haut : le sujet (menu) et son contexte, les réglages à droite.
        haut = self.haut = tk.Frame(r, bg=FOND)
        gauche = tk.Frame(haut, bg=FOND)
        gauche.pack(side="left", fill="x", expand=True)
        ligne = tk.Frame(gauche, bg=FOND, cursor="hand2")
        ligne.pack(anchor="w")
        self.l_sujet = tk.Label(ligne, textvariable=self.v_sujet, font=(SEMI, 14), bg=FOND, fg=TEXTE)
        self.l_sujet.pack(side="left")
        texte, police = icone("bas", "⌄")
        self.l_chevron = tk.Label(ligne, text=texte, font=(police, 9), bg=FOND, fg=DOUX)
        self.l_chevron.pack(side="left", padx=(px(6), 0), pady=(px(4), 0))
        for w in (ligne, self.l_sujet, self.l_chevron):
            w.bind("<ButtonRelease-1>", self._menu_sujets)
        self.l_contexte = tk.Label(gauche, text="", font=(POLICE, 9), bg=FOND, fg=DOUX)
        self.l_contexte.pack(anchor="w")
        texte, police = icone("reglages", "⚙")
        self.b_reglages = Bouton(haut, texte, self._basculer_reglages, role="nu", taille=13, police=police,
                                 pad=(8, 4))
        self.b_reglages.pack(side="right", anchor="n")

        # Bas : une seule action mise en avant selon l'état.
        bas = self.bas = tk.Frame(r, bg=FOND)
        self.b_ecouter = Bouton(bas, "Chargement…", self.bascule, role="accent", taille=11, pad=(14, 9))
        self.live = tk.Frame(bas, bg=FOND)
        self.live.columnconfigure(1, weight=1)
        self.b_stop = Bouton(self.live, "■  Stop", self.bascule, role="stop", taille=10, pad=(10, 9))
        self.b_stop.grid(row=0, column=0, sticky="nsew", padx=(0, px(6)))
        self.b_question = Bouton(self.live, "Question", self.question, role="accent", taille=11, pad=(14, 9))
        self.b_question.grid(row=0, column=1, sticky="nsew")
        self.b_ecran = Bouton(self.live, "Écran", lambda: self.question(True), taille=10, pad=(10, 9))
        self.b_ecran.grid(row=0, column=2, sticky="nsew", padx=(px(6), 0))
        self.statut = tk.Label(r, text="", bg=FOND, fg=DOUX, font=(POLICE, 9), anchor="w", justify="left",
                               wraplength=px(420))

        self.corps = tk.Frame(r, bg=FOND)
        self._vue_reponse()
        self._vue_reglages()
        self._empiler()
        self.b_ecouter.pack(fill="x")
        self.v_micro.trace_add("write", lambda *_: self._resume_reglages())
        # dossiers déjà choisis (les plus récents d'abord) ; au début, les exemples livrés avec l'appli
        self.dossiers = [d for d in self.reglages.get("dossiers", moteur.liste_sujets()) if os.path.isdir(d)]
        self._choisir_sujet(self.reglages.get("sujet"))
        self._resume_reglages()
        self._libelle_mode()
        self._choisir_mode(self.mode)
        self._page(0)

    def _empiler(self):
        """Ordre d'empilement : haut, bas, statut, puis la réponse prend tout le reste."""
        for w in (self.haut, self.bas, self.statut, self.corps):
            w.pack_forget()
        self.haut.pack(side="top", fill="x", padx=px(16), pady=(px(12), px(10)))
        self.bas.pack(side="bottom", fill="x", padx=px(14), pady=(0, px(14)))
        self.statut.pack(side="bottom", fill="x", padx=px(16), pady=(px(8), px(8)))
        self.corps.pack(fill="both", expand=True, padx=px(14))

    def _vue_reponse(self):
        v = self.v_rep = tk.Frame(self.corps, bg=FOND)
        v.pack(fill="both", expand=True)
        barre = tk.Frame(v, bg=FOND)
        barre.pack(fill="x", pady=(0, px(8)))
        self.s_pages = Segments(barre, ((0, "Réponse"), (1, "Vérification")), self._page)
        self.s_pages.pack(side="left")
        self.s_longueur = Segments(barre, (("court", "Court"), ("long", "Détaillé")),
                                   lambda c: (c == "court") != self.v_rapide.get() and self.changer_mode())
        self.s_longueur.pack(side="right")
        self.l_touche_mode = tk.Label(barre, text="", bg=FOND, fg=DOUX, font=(POLICE, 8))
        self.l_touche_mode.pack(side="right", padx=(0, px(6)))

        self.carte = tk.Frame(v, bg=CARTE)
        self.carte.pack(fill="both", expand=True)
        self.alt = tk.Frame(self.carte, bg=CARTE)       # « autre question possible », seulement s'il y en a
        texte, police = icone("gauche", "‹")
        self.b_prec = Bouton(self.alt, texte, lambda: self._choisir(-1), role="nu", taille=9, police=police,
                             pad=(6, 2))
        texte, police = icone("droite", "›")
        self.b_suiv = Bouton(self.alt, texte, lambda: self._choisir(1), role="nu", taille=9, police=police,
                             pad=(6, 2))
        self.l_choix = tk.Label(self.alt, font=(POLICE, 9), fg=DOUX, bg=CARTE)
        self.l_choix.pack(side="left", padx=(px(14), 0))
        self.b_suiv.pack(side="right", padx=(0, px(6)))
        self.b_prec.pack(side="right")
        self.t_rep = tk.Text(self.carte, wrap="word", bg=CARTE, fg=TEXTE, relief="flat", bd=0, height=1,
                             padx=px(16), pady=px(14), font=(POLICE, 12), highlightthickness=0,
                             spacing1=px(1), spacing3=px(5), state="disabled", cursor="arrow")
        self.t_rep.tag_configure("titre", font=(SEMI, 13), spacing3=px(10))
        self.t_rep.tag_configure("vide", foreground=DOUX, font=(POLICE, 11))
        self.t_rep.tag_configure("q", foreground=TEXTE, font=(SEMI, 11))
        self.t_rep.tag_configure("code", font=("Consolas", 10), background="#141416", foreground="#d6e4ff",
                                 lmargin1=px(8), lmargin2=px(8))
        self.t_rep.pack(fill="both", expand=True)
        self.t_son = tk.Text(v, wrap="word", bg=FOND, fg=DOUX, relief="flat", bd=0, height=4,
                             padx=px(2), pady=px(6), font=(POLICE, 9), highlightthickness=0, state="disabled")

    def _vue_reglages(self):
        """Réglages dans leur propre vue, en groupes comme les réglages d'Apple."""
        v = self.v_regl = tk.Frame(self.corps, bg=FOND)
        titre = tk.Frame(v, bg=FOND)
        titre.pack(fill="x", pady=(0, px(10)))
        tk.Label(titre, text="Réglages", font=(SEMI, 13), bg=FOND, fg=TEXTE).pack(side="left")
        Bouton(titre, "Terminé", self._basculer_reglages, role="accent", taille=9, pad=(12, 3)).pack(side="right")
        self.l_bloque = tk.Label(v, text="", font=(POLICE, 9), bg=FOND, fg=ORANGE, anchor="w")

        def groupe(nom):
            tk.Label(v, text=nom, font=(SEMI, 9), bg=FOND, fg=DOUX).pack(anchor="w", padx=px(4),
                                                                          pady=(px(6), px(4)))
            g = tk.Frame(v, bg=CARTE, padx=px(12), pady=px(4))
            g.pack(fill="x", pady=(0, px(8)))
            return g

        def ligne(g, nom, widget=None, sep=True):
            if sep and g.winfo_children():
                tk.Frame(g, bg=CHAMP, height=1).pack(fill="x")
            l = tk.Frame(g, bg=CARTE)
            l.pack(fill="x", pady=px(7))
            if nom:
                tk.Label(l, text=nom, font=(POLICE, 10), bg=CARTE, fg=TEXTE).pack(side="left")
            return l

        g = groupe("Quand répondre")
        self.s_modes = Segments(ligne(g, None), MODES, self._choisir_mode)
        self.s_modes.configure(bg=CHAMP)
        self.s_modes.pack(fill="x")
        self.l_mode = tk.Label(g, text="", font=(POLICE, 9), bg=CARTE, fg=DOUX, anchor="w", justify="left",
                               wraplength=px(380))
        self.l_mode.pack(fill="x", pady=(0, px(6)))

        g = groupe("Écoute")
        l = ligne(g, "Langue")
        self.c_langue = ttk.Combobox(l, values=list(LANGUES), state="readonly", font=(POLICE, 10), width=22)
        self.c_langue.set(self.reglages.get("langue", "Français"))
        self.c_langue.bind("<<ComboboxSelected>>", lambda _: self._resume_reglages())
        self.c_langue.pack(side="right")
        l = ligne(g, "Écran")
        try:
            ecrans = moteur.liste_ecrans()
        except Exception:
            logging.exception("écrans")
            ecrans = ["Écran 1"]
        self.c_ecran = ttk.Combobox(l, values=ecrans, state="readonly", font=(POLICE, 10), width=22)
        self.c_ecran.current(min(self.reglages.get("ecran", 1), len(ecrans)) - 1)
        self.c_ecran.pack(side="right")
        tk.Frame(g, bg=CHAMP, height=1).pack(fill="x")
        Interrupteur(g, "Écouter aussi mon micro", self.v_micro).pack(fill="x", pady=px(8))

        g = groupe("Modèle")
        l = ligne(g, "Modèle")
        self.c_modele = ttk.Combobox(l, textvariable=self.v_modele, state="disabled", font=(POLICE, 10), width=22)
        self.c_modele.bind("<<ComboboxSelected>>", self._modele_choisi)
        self.c_modele.pack(side="right")
        tk.Frame(g, bg=CHAMP, height=1).pack(fill="x")
        Interrupteur(g, "Réfléchir avant de répondre (plus lent)", self.v_penser).pack(fill="x", pady=px(8))
        tk.Frame(g, bg=CHAMP, height=1).pack(fill="x")
        Interrupteur(g, "Afficher ce qui a été entendu", self.v_son, self._montrer_son).pack(fill="x", pady=px(8))

    def _basculer_reglages(self):
        if self.v_regl.winfo_manager():
            self.v_regl.pack_forget()
            self.v_rep.pack(fill="both", expand=True)
        else:
            self.v_rep.pack_forget()
            self.v_regl.pack(fill="both", expand=True)

    # La réponse arrive en deux parties : « • points rapides », puis « === », puis le texte complet.
    def _partie(self):
        self.a_titre = False
        if self.page:
            return self.reponse2.strip() or self.attente2
        if self.choix and not self._courante().strip():
            self.a_titre = True
            return "%s\n(réponse en préparation…)" % self.autres[self.choix - 1][0]
        question, reste = moteur.question_de(self._courante())
        rapide, complet = decouper(reste)
        texte = rapide if self.v_rapide.get() else (complet or rapide)   # complet pas encore arrivé
        if DANGER.search(reste) and not re.search(r"ATTENTION|LET OP|WARNING", reste, re.I):
            texte = "⚠ Commande destructrice : vérifie avant de lancer.\n" + texte
        if question:
            self.a_titre = True
            texte = question + "\n" + texte
        return texte

    def _titrer(self):
        """La question posée, en tête de la réponse, en plus gros ; sans réponse, ce qu'il faut faire."""
        z = self.t_rep
        z.tag_remove("titre", "1.0", "end")
        if self.a_titre:
            z.tag_add("titre", "1.0", "1.end")
        if not z.get("1.0", "end").strip():
            etat = z.cget("state")
            z.configure(state="normal")
            p = moteur.du_sujet("entrainement.md")
            if p and os.path.exists(p) and self.etat != "enregistre":
                with open(p, encoding="utf-8") as f:
                    lignes = f.read().strip().split("\n")
                z.insert("end", "Pour t'entraîner : les questions probables\n", "titre")
                for l in lignes:
                    if l.startswith("## "):
                        z.insert("end", "\n" + l[3:] + "\n", "q")
                    elif not l.startswith("# ") and l.strip() != "===":
                        z.insert("end", l + "\n", "vide")
            else:
                z.insert("1.0", VIDE[self.mode], "vide")
            z.configure(state=etat)

    def _flux(self):
        """Pendant la réponse : ajoute ce qui arrive, ou réécrit si la partie affichée change."""
        texte = self._partie()
        if self.affiche and texte.startswith(self.affiche):   # vide = texte d'attente affiché : on réécrit
            self._ecrire(self.t_rep, texte[len(self.affiche):], ajouter=True)
        else:
            self._ecrire(self.t_rep, texte)
        self._titrer()
        self.affiche = texte

    def _courante(self):
        if self.page:
            return self.reponse2
        return self.autres[self.choix - 1][1] if self.choix else self.reponse

    def _choisir(self, d):
        """‹ › / F7 : passe à une autre question possible (déjà préparée en fond) ou y revient."""
        n = len(self.autres) + 1
        if n == 1:
            return
        self.choix = (self.choix + d) % n          # F7 après la dernière : retour à la première
        self._nav()
        self._page(0)
        self._afficher(self._partie())

    def _nav(self):
        n = len(self.autres) + 1
        if n == 1 or self.page:
            self.alt.pack_forget()
            return
        if not self.alt.winfo_manager():
            self.alt.pack(fill="x", pady=(px(8), 0), before=self.t_rep)
        prete = not self.choix or self.autres[self.choix - 1][2]
        touche = "   %s" % self.raccourci_autre if self.raccourci_autre else ""
        self.l_choix.configure(text="%s %d sur %d%s%s" % (
            "Question la plus probable," if not self.choix else "Autre question possible,",
            self.choix + 1, n, "" if prete else " …", touche))

    def _page(self, i, titre=None, couleur=None):
        """Segment 0 = réponse instantanée, 1 = vérification (arrive après)."""
        if titre:
            return self.s_pages.nommer(1, titre, couleur)
        self.page = i
        self.s_pages.choisir(i)
        self._nav()
        self.affiche = None
        self._afficher(self._partie() if self._courante() or i else "")

    def _choisir_mode(self, m):
        if self.etat in ("pret", "chargement"):
            self.mode = m
        self.s_modes.choisir(self.mode)
        self.l_mode.configure(text=EXPLIQUE_MODE[self.mode])
        self._resume_reglages()
        if self.etat == "pret":
            self.statut.configure(text=self._aide())
            self._aller("pret")

    def changer_mode(self):
        self.v_rapide.set(not self.v_rapide.get())
        self._libelle_mode()
        if self._courante():
            self._afficher(self._partie())

    def _libelle_mode(self):
        self.s_longueur.choisir("court" if self.v_rapide.get() else "long")
        self.l_touche_mode.configure(text=self.raccourci_mode or "")

    def _afficher(self, texte):
        """Réécrit la réponse finie avec des blocs de code et un bouton Copier."""
        self.affiche = None
        z = self.t_rep
        haut = z.yview()[0]
        z.configure(state="normal")
        z.delete("1.0", "end")
        for i, bout in enumerate(re.split(r"```[^\n`]*\n?(.*?)```", texte, flags=re.S)):
            if i % 2 == 0:
                z.insert("end", bout.replace("`", "").replace("**", ""))  # texte à lire à voix haute
                continue
            code = bout.rstrip("\n")
            b = Bouton(z, "Copier", None, taille=8, pad=(8, 1))
            b.commande = lambda c=code, b=b: self._copier(c, b)
            z.insert("end", "\n")
            z.window_create("end", window=b)
            z.insert("end", "\n" + code + "\n", "code")
        self._titrer()
        z.configure(state="disabled")
        z.yview_moveto(haut)

    def _copier(self, code, bouton):
        self.r.clipboard_clear()
        self.r.clipboard_append(code)
        bouton.regler(texte="Copié")
        self.r.after(1500, lambda: bouton.winfo_exists() and bouton.regler(texte="Copier"))

    def _montrer_son(self):
        if self.v_son.get():
            self.t_son.pack(side="bottom", fill="x", pady=(px(6), 0), before=self.carte)
        else:
            self.t_son.pack_forget()

    def _ecrire(self, zone, texte, ajouter=False):
        zone.configure(state="normal")
        if not ajouter:
            zone.delete("1.0", "end")
        en_bas = zone.yview()[1] > 0.98
        zone.insert("end", texte)
        zone.configure(state="disabled")
        if ajouter and en_bas:
            zone.see("end")
        if zone is self.t_rep and not ajouter:
            self._titrer()

    def _compacter(self):
        """Petite barre pendant l'enregistrement, pour ne pas cacher l'écran."""
        self.r.update_idletasks()
        self.position = (self.r.winfo_x(), self.r.winfo_y())
        self.grand = "%dx%d" % (self.r.winfo_width(), self.r.winfo_height())
        for w in (self.haut, self.statut, self.corps):
            w.pack_forget()
        self.bas.pack_configure(pady=px(14))
        self.r.minsize(px(300), 1)
        self.r.update_idletasks()
        self.r.geometry("%dx%d" % (px(380), self.bas.winfo_reqheight() + px(28)))

    def _agrandir(self):
        if not self.corps.winfo_manager():
            self._empiler()
            self.r.minsize(px(380), px(420))
            self.r.geometry(self.grand)

    def _masque(self):
        """Rectangle de notre fenêtre, bordures comprises."""
        r = self.r
        bord, titre = r.winfo_rootx() - r.winfo_x(), r.winfo_rooty() - r.winfo_y()
        return (r.winfo_x(), r.winfo_y(), r.winfo_width() + 2 * bord,
                r.winfo_height() + titre + bord)

    def _resume_reglages(self):
        """Sous le sujet : les choix qui changent la façon de répondre, lisibles d'un coup d'œil."""
        self.l_contexte.configure(text=" · ".join(
            [dict(MODES)[self.mode], self.c_langue.get()] + (["micro"] if self.v_micro.get() else [])))

    # --------------------------------------------------------------- Sujets
    def _menu_sujets(self, _=None):
        if self.etat not in ("pret", "chargement"):
            return
        m = tk.Menu(self.r, tearoff=0)
        choisi = tk.StringVar(value=moteur.sujet or "")
        m.add_radiobutton(label=SANS_SUJET, value="", variable=choisi, command=lambda: self._choisir_sujet(None))
        if self.dossiers:
            m.add_separator()
        for d in self.dossiers:
            m.add_radiobutton(label="%s   (%s)" % (os.path.basename(d), os.path.dirname(d)), value=d,
                              variable=choisi, command=lambda d=d: self._choisir_sujet(d))
        m.add_separator()
        m.add_command(label="Choisir un dossier…", command=self._parcourir)
        if moteur.sujet:
            m.add_command(label="Ouvrir le dossier", command=lambda: os.startfile(moteur.sujet))
            m.add_command(label="Relire tout le dossier", command=lambda: self._preparer(forcer=True))
        self._menu = m           # garder une référence, sinon la variable des boutons radio disparaît
        self._menu_var = choisi
        try:
            m.tk_popup(self.l_sujet.winfo_rootx(), self.l_sujet.winfo_rooty() + self.l_sujet.winfo_height())
        finally:
            m.grab_release()

    def _parcourir(self):
        from tkinter import filedialog
        d = filedialog.askdirectory(parent=self.r, title="Dossier avec tout le contexte de la discussion",
                                    initialdir=moteur.sujet or os.path.expanduser("~"))
        if d:
            self._choisir_sujet(os.path.abspath(d))

    def _choisir_sujet(self, dossier):
        if dossier and not os.path.isdir(dossier):
            dossier = None
        self.v_sujet.set(os.path.basename(dossier) if dossier else SANS_SUJET)
        if dossier:
            self.dossiers = [dossier] + [d for d in self.dossiers if d != dossier][:7]
        change = dossier != moteur.sujet
        moteur.sujet = dossier
        self._afficher_vide()
        if self.etat == "pret":
            self._preparer()
        if change and self.etat == "pret" and self.v_modele.get():   # remet la consigne en cache tout de suite
            threading.Thread(target=moteur.garder_consigne, args=(self.v_modele.get(),), daemon=True).start()

    def _preparer(self, forcer=False):
        """Lit le dossier si des documents ont été ajoutés, changés ou enlevés depuis la dernière fois."""
        dossier = moteur.sujet
        if not dossier or self.etat != "pret" or not (forcer or not preparer.a_jour(dossier)):
            return
        self.annule_prep = threading.Event()
        self._aller("prepare")
        self.statut.configure(text="Je lis le dossier %s…" % os.path.basename(dossier))
        modele, langue, annule = self.v_modele.get(), LANGUES.get(self.c_langue.get()), self.annule_prep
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
            self.statut.configure(text="Lecture du dossier (%d %%) : %s" % (100 * self.part_prep, texte))
            return
        self._aller("pret")
        self.part_prep = 0
        if fin:
            self.statut.configure(text="Lecture arrêtée." if fin == "annulé" else "Problème : " + fin)
        else:
            self.statut.configure(text="Dossier prêt. " + self._aide())
            if self.v_modele.get():
                threading.Thread(target=moteur.garder_consigne, args=(self.v_modele.get(),), daemon=True).start()
        self._afficher_vide()

    def _afficher_vide(self):
        """Rien à afficher : les questions d'entraînement du dossier, sinon ce qu'il faut faire."""
        if self.reponse or self.reponse2 or self.etat == "enregistre":
            return
        self.page, self.autres, self.choix = 0, [], 0
        self.s_pages.choisir(0)
        self._nav()
        self._afficher("")

    # -------------------------------------------------------------- Actions
    def _aller(self, etat):
        self.etat = etat
        if etat == "enregistre":
            self.b_ecouter.pack_forget()
            self.live.pack(fill="x")
        else:
            self.live.pack_forget()
            self.b_ecouter.pack(fill="x")
        texte, role, actif = {
            "chargement": ("Chargement…", "accent", False),
            "pret": ("Enregistrer" if self.mode == "arret" else "Écouter", "accent", True),
            "enregistre": ("", "accent", True),
            "arret": ("Analyse…", "normal", False),
            "reflechit": ("Annuler", "normal", True),
            "prepare": ("Arrêter la lecture du dossier", "normal", True),
        }[etat]
        self.b_ecouter.regler(texte=texte, role=role, actif=actif,
                              touche=(self.raccourci or "") if etat == "pret" else "")
        self.b_question.regler(texte="Répondre" if self.mode == "arret" else "Question",
                               touche=self.raccourci_question or "")
        self.b_ecran.regler(touche=self.raccourci_ecran or "")
        self.s_modes.activer(etat in ("pret", "chargement"))
        libre = "readonly" if etat == "pret" else "disabled"
        for c in (self.c_modele, self.c_ecran, self.c_langue):
            c.configure(state=libre)
        self.l_chevron.configure(fg=DOUX if etat in ("pret", "chargement") else FOND)
        if etat == "pret":
            self.l_bloque.pack_forget()
        elif not self.l_bloque.winfo_manager():
            self.l_bloque.configure(text="Arrête l'écoute pour changer ces réglages.")
            self.l_bloque.pack(fill="x", padx=px(4), pady=(0, px(4)), after=self.v_regl.winfo_children()[0])

    def bascule(self):
        if self.etat == "prepare":
            self.annule_prep.set()
            self.statut.configure(text="J'arrête après l'étape en cours…")
            return
        if self.etat == "pret":
            self._ecrire(self.t_rep, "")
            self._ecrire(self.t_son, "")
            self.reponse, self.reponse2, self.affiche, self.attente2 = "", "", None, ATTENTE
            self.autres, self.choix = [], 0
            self._nav()
            self._page(1, "Vérification")
            self._page(0)
            self._aller("enregistre")
            self._afficher("")        # pendant l'écoute : plus l'entraînement, juste ce qu'il faut faire
            touche = " (%s)" % self.raccourci_question if self.raccourci_question else ""
            self.statut.configure(text=AIDE_MODE[self.mode] % (touche if self.mode != "auto" else ""))
            if self.mode == "arret":   # on ne lit rien pendant l'enregistrement : petite barre
                self._compacter()
            self.r.update()
            self.moteur.masque = self._masque()
            self.debut = time.monotonic()
            self.alerte = ""
            self.session = self.moteur.demarrer(
                self.v_modele.get(), self.c_ecran.current() + 1, self.v_micro.get(),
                self.v_penser.get(), self.mode == "auto", LANGUES.get(self.c_langue.get(), "fr"),
                self.mode == "appui")
        elif self.etat == "enregistre":
            self.moteur.arreter(self.session)
            self._aller("arret")
        elif self.etat == "reflechit":
            self.moteur.annuler(self.session)
            self.session = None
            self._aller("pret")
            self.statut.configure(text="Annulé.")

    def question(self, ecran=False):
        if self.etat != "enregistre" or not self.session:
            return
        if not self.session.direct:   # mode « Après Stop » : Question = Stop et réponds
            return self.bascule()
        self.moteur.question(self.session, ecran)
        self.statut.configure(text="Je lis la question à l'écran…" if ecran else "Je cherche la question…")

    def _modele_choisi(self, _):
        self._aller("chargement")
        self.statut.configure(text="Chargement de %s en mémoire…" % self.v_modele.get())
        self.moteur.changer_modele(self.v_modele.get())

    def quitter(self):
        if self.session:
            self.moteur.annuler(self.session)
        if self.v_modele.get():
            try:
                with open(REGLAGES, "w", encoding="utf-8") as f:
                    json.dump({"modele": self.v_modele.get(), "micro": self.v_micro.get(),
                               "ecran": self.c_ecran.current() + 1,
                               "penser": self.v_penser.get(), "mode": self.mode,
                               "langue": self.c_langue.get(), "rapide": self.v_rapide.get(),
                               "sujet": moteur.sujet, "dossiers": self.dossiers}, f)
            except OSError:
                logging.exception("réglages")
        self.r.destroy()

    # ----------------------------------------------------------- Événements
    def _boucle(self):
        try:
            while True:
                self._traiter(*self.file.get_nowait())
        except queue.Empty:
            pass
        if self.etat == "enregistre":
            self.moteur.masque = self._masque()
            s = int(time.monotonic() - self.debut)
            self.b_stop.regler(texte="■  %d:%02d" % (s // 60, s % 60))
        self.r.after(40, self._boucle)

    def _traiter(self, genre, d, session):
        if genre == "prep":
            return self._fin_preparation(d, session)
        if session is not None and session is not self.session:
            return               # reste d'un enregistrement annulé
        if genre == "statut":
            self.statut.configure(text=d)
        elif genre == "modeles":
            self.c_modele.configure(values=d[0])
            self.v_modele.set(d[1])
            self._resume_reglages()
        elif genre == "pret":
            self._aller("pret")
            self.statut.configure(text=self._aide())
            self._preparer()          # dossier choisi avant que le modèle soit prêt
        elif genre == "raccourci":
            (self.raccourci, self.raccourci_mode, self.raccourci_question, self.raccourci_autre,
             self.raccourci_ecran) = d
            self._nav()
            self._libelle_mode()
            self._aller(self.etat)
            if self.etat == "pret":
                self.statut.configure(text=self._aide())
        elif genre == "bascule":
            self.bascule()
        elif genre == "alerte":
            self.alerte = "  (%s)" % d
        elif genre == "capture_finie":
            self._agrandir()
            self._aller("reflechit")
            self.statut.configure(text="Analyse en cours…" + self.alerte)
        elif genre == "entendu":
            self._ecrire(self.t_son, d or "(aucune parole entendue)")
        elif genre == "nouvelle":
            self.reponse, self.reponse2 = "", ""
            self.autres, self.choix = [], 0
            self._nav()
            self.attente2 = "La vérification commence dès que la réponse est finie…"
            self._page(1, "Vérification")
            self.affiche = None
            self._ecrire(self.t_rep, self.attente2 if self.page else "")
            self.statut.configure(text="Réponse…")
        elif genre == "autres":
            self.autres = [[q, "", False] for q in d]
            self._nav()
        elif genre == "autre_morceau":
            i, m = d
            if i < len(self.autres):
                self.autres[i][1] += m
                if self.page == 0 and self.choix == i + 1:
                    self._flux()
        elif genre == "autre_fin":
            if d < len(self.autres):
                self.autres[d][2] = True
                self._nav()
                if self.page == 0 and self.choix == d + 1:
                    self._afficher(self._partie())
        elif genre == "autre":
            self._choisir(1)
        elif genre == "nouvelle2":
            self.reponse2, self.attente2 = "", "Je contrôle chaque affirmation (environ 5 s)…"
            self._page(1, "Vérification…")
            if self.page == 1:
                self.affiche = None
                self._ecrire(self.t_rep, self.attente2)
        elif genre == "morceau2":
            self.reponse2 += d
            if self.page == 1:
                self._flux()
        elif genre == "fin2":
            self.attente2 = "(la vérification n'a rien donné)"
            douteux = d[1].lstrip().startswith("⚠")
            self._page(1, "À corriger" if douteux else "Vérifié", ORANGE if douteux else VERT)
            if self.page == 1:
                self._afficher(self._partie())
        elif genre == "coupe":
            self._ecrire(self.t_rep, " …", ajouter=True)
            self.statut.configure(text="Coupé. J'écoute la suite…")
        elif genre == "fin_tour":
            if self.page == 0:
                self._afficher(self._partie())
            self.statut.configure(text=("Début de réponse %.1f s après sa phrase, complète en "
                                        "%.1f s. J'écoute…" % d).replace(".", ",", 2))
        elif genre == "fini_direct":
            self.session = None
            self._aller("pret")
            if self._courante():
                self._afficher(self._partie())
            self.statut.configure(text="Mode direct arrêté." + self.alerte)
        elif genre == "mode":
            self.changer_mode()
        elif genre == "question":
            self.question()
        elif genre == "ecran":
            self.question(True)
        elif genre == "morceau":
            self.reponse += d
            if self.page == 0:
                self._flux()
        elif genre == "fini":
            self.session = None
            self._aller("pret")
            self._page(0)
            self.statut.configure(text=("Après Stop : son transcrit en %.1f s, début de réponse "
                                        "en %.1f s, complète en %.1f s." % d).replace(".", ",", 3)
                                  + self.alerte)
        elif genre == "erreur":
            self._agrandir()
            self._ecrire(self.t_rep, d)
            if session is None and self.etat == "chargement":
                self.b_ecouter.regler(texte="Pas prêt", actif=False)
                self.statut.configure(text="Problème au chargement :")
                if self.c_modele.cget("values"):
                    self.c_modele.configure(state="readonly")
            else:
                self.session = None
                self._aller("pret")
                self.statut.configure(text="Erreur :")

    raccourci = raccourci_mode = raccourci_question = raccourci_autre = raccourci_ecran = affiche = None
    autres = ()        # [question, réponse, finie] des autres questions possibles
    choix = 0          # 0 = la question la plus probable, i = autres[i - 1]
    alerte = ""
    reponse = reponse2 = ""
    page = 0
    part_prep = 0
    a_titre = False
    attente2 = ATTENTE

    def _aide(self):
        t = " (%s)" % self.raccourci if self.raccourci else ""
        q = " (%s)" % self.raccourci_question if self.raccourci_question else ""
        return {"appui": "Prêt. Écouter%s, puis Question%s à chaque question." % (t, q),
                "auto": "Prêt. Écouter%s : je réponds tout seul après chaque phrase." % t,
                "arret": "Prêt. Enregistrer%s, puis Stop pour la réponse." % t}[self.mode]


if __name__ == "__main__":
    try:
        App().r.mainloop()
    except Exception:
        logging.exception("arrêt")
        raise

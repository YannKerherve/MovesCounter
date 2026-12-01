"""
Move Counter - count container moves per bay (deck / hold) from MacS3 .mxml plans.

Rules:
- Bays: a 40 ft / 45 ft container occupies the centre bay c (e.g. 2, 6, 10 ...).
  20 ft containers are in c-1 (forward) and c+1 (aft).
- 1 container 40/45 ft = 1 move.
- Two 20 ft in the same centre, row and tier = 1 move. A single 20 ft = 1 move.
- Deck if tier >= 70, hold otherwise.
- CC containers are counted like CN.
- Arrival plan: discharges (POD = port). Departure plan: loads (POL = port).
"""

import csv
import os
import xml.etree.ElementTree as ET
from collections import defaultdict
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

APP_TITLE = "Move Counter"
APP_VERSION = "1.0"
AUTHOR = "Yann Kerhervé"
EMAIL = "ya.kerherve@gmail.com"
CONTACT = "CMACGM-ENSM"
ICON_FILE = "ico.ico"

LONGUEUR_20PI = 6.058
TIER_PONT_MIN = 70

THEMES = {
    "Modern": dict(
        bg="#f4f6f8", panel="#ffffff", fg="#1f2937", muted="#6b7280",
        accent="#2563eb", accent_fg="#ffffff", head_bg="#1e3a5f", head_fg="#ffffff",
        sel="#dbeafe",
        font=("Segoe UI", 10), font_b=("Segoe UI", 10, "bold"), font_t=("Segoe UI", 15, "bold"),
    ),
    "Retro": dict(
        bg="#0b1d3a", panel="#132c57", fg="#ffcc00", muted="#ff8c1a",
        accent="#ff6a13", accent_fg="#0b1d3a", head_bg="#1f4e9c", head_fg="#ffcc00",
        sel="#ff6a13",
        font=("Courier New", 10), font_b=("Courier New", 10, "bold"), font_t=("Courier New", 16, "bold"),
    ),
}

ABOUT_TEXT = f"""{APP_TITLE}  v{APP_VERSION}

Counts container moves per bay (deck / hold) from MacS3 .mxml plans.

LICENCE
- Free to use and to distribute.
- NO WARRANTY: the software is provided "as is", without any guarantee of any kind.
- The developer cannot be held liable for any damage or error resulting from its use.

AUTHOR
{AUTHOR}
{EMAIL}
{CONTACT}
"""


def _local(tag):
    return tag.split("}")[-1]


def lire_conteneurs(chemin):
    """Read all containers from the .mxml file (streaming, for large files)."""
    conteneurs = []
    for _, el in ET.iterparse(chemin, events=("end",)):
        if _local(el.tag) == "Containers":
            conteneurs.append({_local(c.tag): (c.text or "").strip() for c in el})
            el.clear()
    return conteneurs


def centre_baie(baie):
    if baie % 4 == 1:
        return baie + 1
    if baie % 4 == 3:
        return baie - 1
    return baie


def compter(conteneurs, port, type_plan):
    """
    type_plan: 'arrivee' (discharges, field POD) or 'depart' (loads, field POL).
    Returns ({bay_centre: {'pont': n, 'cale': n}}, total_deck, total_hold, nb_containers).
    """
    champ_port = "POD" if type_plan == "arrivee" else "POL"
    selection = [c for c in conteneurs if c.get(champ_port) == port]

    resultat = defaultdict(lambda: {"pont": 0, "cale": 0})
    vingt_pi = defaultdict(int)

    for c in selection:
        baie = int(c["Bay"])
        tier = int(c["Tier"])
        zone = "pont" if tier >= TIER_PONT_MIN else "cale"
        centre = centre_baie(baie)
        longueur = float(c.get("Length") or 0)

        if abs(longueur - LONGUEUR_20PI) < 0.1:
            vingt_pi[(centre, c["Row"], c["Tier"], zone)] += 1
        else:
            resultat[centre][zone] += 1

    for (centre, _rangee, _tier, zone), n in vingt_pi.items():
        resultat[centre][zone] += (n + 1) // 2

    total_pont = sum(v["pont"] for v in resultat.values())
    total_cale = sum(v["cale"] for v in resultat.values())
    return dict(sorted(resultat.items())), total_pont, total_cale, len(selection)


def exporter_csv(chemin_sortie, resultat, total_pont, total_cale):
    with open(chemin_sortie, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Bay", "Deck", "Hold", "Total"])
        for baie, v in resultat.items():
            w.writerow([baie, v["pont"], v["cale"], v["pont"] + v["cale"]])
        w.writerow(["TOTAL", total_pont, total_cale, total_pont + total_cale])


class Application:
    def __init__(self, root):
        self.root = root
        self.theme_name = "Modern"
        self.var_port = tk.StringVar(value="JMKIN")
        self.etat = {
            "conteneurs": None, "type": None, "resultat": None,
            "tp": 0, "tc": 0, "nb": 0, "statut": "No file imported.",
        }
        self.root.title(APP_TITLE)
        self.root.geometry("700x580")
        self.root.minsize(620, 500)
        self._icone(self.root)
        self.root.bind("<F5>", lambda e: self.recharger())
        self.construire()

    # ----- helpers -------------------------------------------------------
    def _icone(self, fenetre):
        chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), ICON_FILE)
        try:
            fenetre.iconbitmap(chemin)
        except tk.TclError:
            pass

    def _curseur(self, occupe):
        self.root.config(cursor="watch" if occupe else "")
        self.root.update()

    def _bouton(self, parent, texte, cmd):
        t = self.t
        return tk.Button(parent, text=texte, command=cmd, bg=t["accent"], fg=t["accent_fg"],
                         activebackground=t["fg"], activeforeground=t["bg"], relief="flat",
                         bd=0, font=t["font_b"], padx=10, pady=5, cursor="hand2")

    def _set_statut(self, texte):
        self.etat["statut"] = texte
        if hasattr(self, "label_statut"):
            self.label_statut.config(text=texte)

    def _configurer_styles(self):
        t = self.t
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Treeview", background=t["panel"], fieldbackground=t["panel"],
                        foreground=t["fg"], rowheight=26, font=t["font"], bordercolor=t["bg"])
        style.configure("Treeview.Heading", background=t["head_bg"], foreground=t["head_fg"],
                        font=t["font_b"], relief="flat")
        style.map("Treeview", background=[("selected", t["sel"])],
                  foreground=[("selected", t["fg"])])
        style.map("Treeview.Heading", background=[("active", t["accent"])])

    # ----- construction --------------------------------------------------
    def construire(self):
        for w in self.root.winfo_children():
            w.destroy()
        self.t = THEMES[self.theme_name]
        t = self.t
        self.root.configure(bg=t["bg"])
        self._configurer_styles()
        self._construire_menu()

        en_tete = tk.Frame(self.root, bg=t["head_bg"], padx=14, pady=10)
        en_tete.pack(fill="x")
        titre = "MOVE COUNTER" if self.theme_name == "Retro" else "Move Counter"
        tk.Label(en_tete, text=titre, bg=t["head_bg"], fg=t["head_fg"], font=t["font_t"]).pack(side="left")
        tk.Label(en_tete, text="Bay · deck / hold", bg=t["head_bg"], fg=t["head_fg"],
                 font=t["font"]).pack(side="right")

        barre = tk.Frame(self.root, bg=t["bg"], padx=12, pady=10)
        barre.pack(fill="x")
        tk.Label(barre, text="Port code:", bg=t["bg"], fg=t["fg"], font=t["font_b"]).pack(side="left")
        self.entry_port = tk.Entry(barre, textvariable=self.var_port, width=10, bg=t["panel"],
                                   fg=t["fg"], insertbackground=t["fg"], relief="flat",
                                   font=t["font_b"], highlightthickness=1,
                                   highlightbackground=t["muted"], highlightcolor=t["accent"])
        self.entry_port.pack(side="left", padx=8, ipady=3)
        self.entry_port.bind("<Return>", lambda e: self.recharger())

        boutons = tk.Frame(self.root, bg=t["bg"], padx=12)
        boutons.pack(fill="x")
        for texte, cmd in [
            ("Arrival plan", lambda: self.importer("arrivee")),
            ("Departure plan", lambda: self.importer("depart")),
            ("Reload", self.recharger),
            ("Export CSV", self.exporter),
        ]:
            self._bouton(boutons, texte, cmd).pack(side="left", padx=(0, 6), pady=4)

        self.label_statut = tk.Label(self.root, text=self.etat["statut"], bg=t["bg"], fg=t["muted"],
                                     font=t["font"], anchor="w", padx=12, pady=6, wraplength=660,
                                     justify="left")
        self.label_statut.pack(fill="x")

        cadre = tk.Frame(self.root, bg=t["bg"], padx=12, pady=6)
        cadre.pack(fill="both", expand=True)
        self.tableau = ttk.Treeview(cadre, columns=("bay", "deck", "hold", "total"),
                                    show="headings", height=16)
        for col, titre_col in zip(("bay", "deck", "hold", "total"), ("Bay", "Deck", "Hold", "Total")):
            self.tableau.heading(col, text=titre_col)
            self.tableau.column(col, anchor="center", width=130)
        self.tableau.tag_configure("total", font=t["font_b"], background=t["sel"])
        self.tableau.pack(fill="both", expand=True)
        self.afficher()

    def _construire_menu(self):
        t = self.t
        style_menu = dict(tearoff=0, bg=t["panel"], fg=t["fg"],
                          activebackground=t["accent"], activeforeground=t["accent_fg"])
        barre = tk.Menu(self.root, **style_menu)

        menu_file = tk.Menu(barre, **style_menu)
        menu_file.add_command(label="Import arrival plan (discharges)...",
                              command=lambda: self.importer("arrivee"))
        menu_file.add_command(label="Import departure plan (loads)...",
                              command=lambda: self.importer("depart"))
        menu_file.add_separator()
        menu_file.add_command(label="Export CSV...", command=self.exporter)
        menu_file.add_separator()
        menu_file.add_command(label="Quit", command=self.root.destroy)
        barre.add_cascade(label="File", menu=menu_file)

        menu_edit = tk.Menu(barre, **style_menu)
        menu_edit.add_command(label="Reload (F5)", command=self.recharger)
        menu_edit.add_separator()
        menu_theme = tk.Menu(menu_edit, **style_menu)
        var_theme = tk.StringVar(value=self.theme_name)
        for nom in THEMES:
            menu_theme.add_radiobutton(label=nom, variable=var_theme,
                                       command=lambda n=nom: self.changer_theme(n))
        menu_edit.add_cascade(label="Theme", menu=menu_theme)
        barre.add_cascade(label="Edit", menu=menu_edit)

        menu_info = tk.Menu(barre, **style_menu)
        menu_info.add_command(label="About...", command=self.afficher_info)
        barre.add_cascade(label="Info", menu=menu_info)

        self.root.config(menu=barre)

    # ----- actions -------------------------------------------------------
    def changer_theme(self, nom):
        self.theme_name = nom
        self.construire()

    def importer(self, type_plan):
        chemin = filedialog.askopenfilename(
            title="Choose the .mxml file",
            filetypes=[("MacS3 MXML", "*.mxml"), ("All files", "*.*")],
        )
        if not chemin:
            return
        self._curseur(True)
        try:
            conteneurs = lire_conteneurs(chemin)
        except Exception as e:
            messagebox.showerror("Error", f"Reading failed:\n{e}")
            return
        finally:
            self._curseur(False)
        self.etat.update(conteneurs=conteneurs, type=type_plan)
        self.recalculer()

    def recharger(self):
        if self.etat["conteneurs"] is None:
            messagebox.showinfo("No file", "Import a plan first.")
            return
        self.recalculer()

    def recalculer(self):
        port = self.var_port.get().strip().upper()
        self.var_port.set(port)
        if not port:
            messagebox.showwarning("Missing port", "Enter a port code (e.g. JMKIN).")
            return
        libelle = "discharges (arrival)" if self.etat["type"] == "arrivee" else "loads (departure)"
        resultat, tp, tc, nb = compter(self.etat["conteneurs"], port, self.etat["type"])
        self.etat.update(resultat=resultat, tp=tp, tc=tc, nb=nb)
        if nb == 0:
            msg = (f"No container found for port {port} ({libelle}).\n"
                   f"Check the port code, then press Reload.")
            self._set_statut(msg)
            messagebox.showwarning("No containers", msg)
        else:
            self._set_statut(f"{libelle} at port {port}: {nb} containers, "
                             f"{tp + tc} moves (deck {tp}, hold {tc})")
        self.afficher()

    def afficher(self):
        self.tableau.delete(*self.tableau.get_children())
        r = self.etat["resultat"]
        if r is None:
            return
        for baie, v in r.items():
            self.tableau.insert("", "end", values=(baie, v["pont"], v["cale"], v["pont"] + v["cale"]))
        tp, tc = self.etat["tp"], self.etat["tc"]
        self.tableau.insert("", "end", values=("TOTAL", tp, tc, tp + tc), tags=("total",))

    def exporter(self):
        if self.etat["resultat"] is None:
            messagebox.showinfo("Nothing to export", "Import a plan first.")
            return
        chemin = filedialog.asksaveasfilename(defaultextension=".csv",
                                              filetypes=[("CSV", "*.csv")])
        if chemin:
            exporter_csv(chemin, self.etat["resultat"], self.etat["tp"], self.etat["tc"])
            messagebox.showinfo("Export", "File exported.")

    def afficher_info(self):
        t = self.t
        top = tk.Toplevel(self.root)
        top.title("About")
        top.configure(bg=t["bg"])
        top.resizable(False, False)
        self._icone(top)
        texte = tk.Text(top, width=60, height=16, wrap="word", bg=t["panel"], fg=t["fg"],
                        font=t["font"], relief="flat", padx=12, pady=10)
        texte.insert("1.0", ABOUT_TEXT)
        texte.config(state="disabled")  # read-only
        texte.pack(padx=12, pady=12)
        self._bouton(top, "Close", top.destroy).pack(pady=(0, 12))


if __name__ == "__main__":
    root = tk.Tk()
    Application(root)
    root.mainloop()

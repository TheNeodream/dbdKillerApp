# DbD Killer App

Appka pre Windows k hre Dead by Daylight: prehľad killerov, dve challenge a štatistika killov.

## Spustenie

Dvojklik na `DbdKillerApp.exe` v tomto priečinku. Exe nechaj tu a na plochu si daj odkaz: priečinky
`userdata` a `portraits` hľadá appka vždy vedľa seba.

Exe nie je súčasťou gitu. Zostavíš ho takto:

```
python -m pip install -r requirements.txt
.\build.bat
```

Bez zostavenia sa appka spustí cez `python main.py`.

## Čo vie

- **Menu:** všetci killeri. Kliknutie ukáže ich perky, addony a tvoje štatistiky s nimi.
- **Random Perks (zelené):** random alebo vybraný killer, k tomu 4 random perky a 2 random addony.
- **Win Challenge (červené):** killeri v random poradí, pri každom označíš Win alebo Lost. Prehratí idú
  do ďalšieho kola, kým nemáš výhru s každým. Na konci vidíš, kto padol v ktorom kole. Priebeh sa
  ukladá, takže môžeš appku zavrieť a pokračovať neskôr.
- **Stats (šípka vľavo hore):** zápis killov z poslednej hry, priemer a medián celkovo, za 7 dní a za
  24 hodín.
- **I own this killer:** killer, ktorého odškrtneš, sa nedostane do žiadnej challenge. Negenerujú sa
  ani jeho perky. Ak má perk aj všeobecnú verziu (napr. Deadlock a No Holds Barred), použije sa tá.

## Portréty

Obrázky daj do priečinka `portraits`. Názov súboru je meno killera malými písmenami, bez diakritiky a
s podčiarkovníkom namiesto medzery: `trapper.png`, `ghost_face.png`, `onryo.png`. Presný názov ukáže
appka pri killerovi, ktorý ešte portrét nemá. Funguje png, jpg, jpeg aj webp, reštart netreba.

## Uložené dáta

Všetko je v priečinku `userdata`: `matches.json` (hry), `win_challenge.json` (priebeh challenge) a
`settings.json` (killeri, ktorých nevlastníš). Na zálohu stačí skopírovať tento priečinok.

## Nový killer alebo patch

```
python tools/update_game_data.py
```

Stiahne aktuálnych killerov, perky a addony z
[Dead by Daylight Wiki](https://deadbydaylight.wiki.gg) do `data/gamedata.json`. Exe netreba znova
zostavovať, stačí reštartovať appku. Wiki môže obsahovať aj obsah z testovacej verzie (PTB).

## Vývoj

Logika je v `dbdkiller/`, okno v `dbdkiller/ui/`. Testy: `python -m pytest`.

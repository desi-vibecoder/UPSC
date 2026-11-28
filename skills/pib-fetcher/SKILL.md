---
name: pib-fetcher
description: 'Pull Press Information Bureau (PIB) National English press releases from https://www.pib.gov.in/allRel.aspx?reg=48&lang=1, display each Ministry/Department side heading and news headline as an interactive selection menu in chat, and save selected articles as Markdown files in /home/vivek/UPSC/Current_Affairs/PIB.'
---

# PIB National News Fetcher

Use this skill whenever the user wants to fetch, browse, select, or save PIB press releases into `Current_Affairs/PIB/`.

## Script Location
- `/home/vivek/UPSC/skills/pib-fetcher/scripts/fetch_pib.py` (Python 3 stdlib only; invoke directly with `python3`).

## Interactive Workflow

### Step 1: Pull Releases List
Run the list command to fetch releases from `https://www.pib.gov.in/allRel.aspx?reg=48&lang=1`:

```bash
python3 /home/vivek/UPSC/skills/pib-fetcher/scripts/fetch_pib.py list --json
```

Optional flags:
- `--date DD-MM-YYYY` — fetch releases for a specific date (or `--date all` for the entire current month).
- `--ministry "<text>"` — filter by Ministry/Department name (e.g., `"Finance"`, `"Commerce"`).
- `--days-back N` — automatic fallback days if today currently has 0 releases (default: `7`).

### Step 2: Show Side Heading & News Menu in Chat
Display the fetched releases to the user **before** saving anything:
1. State the date shown (and mention if it fell back to the latest date with releases because today currently has 0 releases).
2. Group entries by their **Side Heading (Ministry / Department)** and show each **News** headline with its sequential menu number (`[1]`, `[2]`, ...) and `PRID`:
   ```markdown
   ### Ministry of Commerce & Industry
   - **[8]** Commerce Ministry Organises Series of Workshops on Opportunities Arising from Free Trade Agreements (FTAs) (`PRID: 2342953`)
   ```
3. Present a clear selection prompt in chat so the user can choose what to save (or preview):
   - By number(s) or range (e.g., `8, 14, 15` or `10-12`)
   - By Ministry / Side Heading (e.g., `all Ministry of Finance` or `Ministry of Finance`)
   - `all` to save every listed release
   - `preview <numbers>` if they want a quick 2-paragraph summary before saving
   - If the filtered/listed set has 10 or fewer items, you may also offer `ask_question` (`is_multi_select: true`) with `<index>. <Ministry>: <Title>` options so the user can tick checkboxes directly.

### Step 3: Preview (Optional)
If the user asks to preview before saving:

```bash
python3 /home/vivek/UPSC/skills/pib-fetcher/scripts/fetch_pib.py preview <PRID_1> <PRID_2> ...
```

### Step 4: Save Selected Articles as Markdown
Once the user selects one or more items, map their chosen menu numbers to `PRID`s and save them into `/home/vivek/UPSC/Current_Affairs/PIB`:

```bash
python3 /home/vivek/UPSC/skills/pib-fetcher/scripts/fetch_pib.py save <PRID_1> <PRID_2> ... --out-dir /home/vivek/UPSC/Current_Affairs/PIB --json
```

Each saved `.md` file (`YYYY-MM-DD_<slug>_<PRID>.md`) includes:
- YAML frontmatter (`date`, `prid`, auto-inferred `tags` such as `PIB`, `CurrentAffairs`, `Prelims`, `GS1`–`GS4`, and Ministry tag)
- Title (`# ...`)
- Ministry / Department, Posted On timestamp, PRID, and official source link
- `## Related UPSC Syllabus` with automatic `[[wikilinks]]` to relevant syllabus notes (`prelims/GS/syllabus`, `mains/GS_1/syllabus`–`GS_4/syllabus`)
- Key Highlights (bulleted subheadings when present)
- Full Release body formatted in clean Markdown (paragraphs, lists, tables, inline photos)

After saving, reply with clickable `file://` links to the created `.md` files.

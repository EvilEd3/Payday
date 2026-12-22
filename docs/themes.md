# Making a Payday theme

A theme changes Payday's colours, fonts and, if you like, the shape of things. The site owner installs it under
**Households and sign-ins, Themes**, and then everyone on that site can pick it under **Settings, Your account,
Appearance**. Payday comes with two you can download there as a starting point: **Riso** and **Seventies**
(their folders are in [`app/theme_packs/`](../app/theme_packs)).

A theme is a `.zip` file with this inside:

```
theme.json        required
theme.css         optional
fonts/*.woff2     optional
```

## theme.json

```json
{
  "id": "sunset",
  "label": "Sunset",
  "about": "Warm oranges on cream.",
  "author": "Your name",
  "light": { "bg": "#F6EFE6", "surface": "#FFFFFF", "...": "..." },
  "dark":  { "bg": "#1A120C", "surface": "#24190F", "...": "..." },
  "ahead": ["#2F4F73", "#8FB0DA"],
  "fonts": [
    { "family": "Sunset Sans", "file": "sunset-sans.woff2", "weight": "300 900", "style": "normal" }
  ]
}
```

- **id**: 2 to 30 lowercase letters, numbers or dashes, starting with a letter. Installing a theme with the same id
  again updates it. It can't be the id of a theme that comes with Payday.
- **label** and **about**: the name and one line people see when choosing.
- **light** and **dark**: every one of these colours, as `#RRGGBB`. People choose Light, Dark or Match this device
  separately, so a theme needs both.

  | Token | Used for |
  |---|---|
  | `bg`, `surface`, `sunk` | the page, cards, and wells inside cards |
  | `ink`, `muted`, `line` | text, quieter text, borders |
  | `bush`, `bush-soft` | money you have, buttons and the accent; the pay card in light mode |
  | `flax`, `flax-soft` | bills coming and pending |
  | `rata`, `rata-soft` | over budget and missed |
  | `on-bush` | text on an accent-coloured button or card |
  | `trend` | the day-rate line in Summary |
  | `c1` | the first chart colour (usually the accent) |

  `c2` to `c8`, more chart colours, are optional.
- **ahead** (optional): the colour of forecast pays, for light and dark.
- **fonts** (optional): up to 6 WOFF2 files from the `fonts` folder, at most 600 KB each. `weight` is a number like
  `400`, or a range like `"300 900"` for a variable font. Use them from `theme.css`. Check the font's licence lets you
  share it (fonts under the SIL Open Font License do), and put the licence in the fonts folder.

## theme.css

Extra styling, used only while your theme is chosen. Write ordinary rules; Payday puts them inside
`:root[data-theme=<your id>] { … }` for you, so `.panel { … }` only changes panels in your theme. `&` means the page's
root element, which is where to change the shared sizes:

```css
& { --r-control: 999px; --r-panel: 6px; --r-hero: 8px 36px; }
body { font-family: "Sunset Sans", system-ui, sans-serif; }
.paycard { box-shadow: 6px 6px 0 var(--flax); }
```

Useful names: `--r-control`, `--r-panel` and `--r-hero` (corner sizes), `.paycard` (the Overview's pay card),
`.pc-figure` (its big amount), `.panel`, `.notice`, `.side` (the menu on wide screens), `.tabbar` (the menu on phones),
`.chip`, and `.m` (every amount of money). Every colour is a variable: `var(--bush)`, `var(--surface)` and so on.

So that a theme can't load anything from elsewhere or run anything, theme.css can't use `@import`, `@font-face` (list
fonts in theme.json instead), backslash escapes, the `<` character, or `url()` other than `data:image/` pictures
(write `<` in an SVG data URL as `%3C`). theme.css can be up to 64 KB, and the whole .zip up to 3 MB.

## Trying it

Zip the files (zipping the folder that holds them works too), install it as the owner, then choose it in your own
settings. Removing a theme puts anyone using it back on the default. Installed themes are kept in the site database,
so a whole-site backup includes them.

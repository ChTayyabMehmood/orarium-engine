# Orarium Design System

## Design direction

Orarium is a light, dense academic workspace. A near-black navigation rail gives the app a fixed point of reference. Warm off-white surfaces carry forms, tables, and timetables. Cobalt marks the primary action, focus, and selection within the page. Acid lime marks the active destination in the dark rail and successful feedback against dark surfaces.

Use flat cards, thin warm borders, and compact typography. Reserve shadows for raised layers such as dialogs and toasts. Give the timetable more visual space than its controls. Keep the shell consistent across academic data, faculty, availability, timetable, history, and settings.

For a different system, keep the visual hierarchy and replace Orarium’s labels, icon choices, and task-specific components with those of the new product. Use the original components and stylesheet for the closest match.

## Foundations

### Copyable font declarations and tokens

The variables and font declarations below are copied from the current Studio stylesheet. The font URLs are relative to the CSS file. Copy the assets to the same relative location or update the URLs to match the new project.

```css
@font-face {
  font-family: "Manrope";
  src: url("vendor/fonts/manrope-latin-wght-normal.woff2") format("woff2");
  font-weight: 200 800;
  font-style: normal;
  font-display: swap;
}
@font-face {
  font-family: "IBM Plex Mono";
  src: url("vendor/fonts/ibm-plex-mono-latin-400-normal.woff2") format("woff2");
  font-weight: 400;
  font-style: normal;
  font-display: swap;
}
@font-face {
  font-family: "IBM Plex Mono";
  src: url("vendor/fonts/ibm-plex-mono-latin-500-normal.woff2") format("woff2");
  font-weight: 500;
  font-style: normal;
  font-display: swap;
}
@font-face {
  font-family: "IBM Plex Mono";
  src: url("vendor/fonts/ibm-plex-mono-latin-600-normal.woff2") format("woff2");
  font-weight: 600;
  font-style: normal;
  font-display: swap;
}

:root {
  --paper: #f3f0e8;
  --paper-2: #faf8f2;
  --paper-3: #ebe6da;
  --surface: #fbf9f4;
  --surface-2: #f0ece2;
  --ink: #171611;
  --ink-2: #2b2921;
  --muted: #6d675b;
  --muted-2: #475569;
  --line: #ddd6c8;
  --line-strong: #c4bcac;
  --cobalt: #2f4bff;
  --cobalt-dark: #2036c9;
  --cobalt-soft: #e7eaff;
  --signal: #d8ff57;
  --coral: #c2410c;
  --coral-soft: #fbe9e5;
  --amber: #d9962e;
  --amber-soft: #fbf0d8;
  --teal: #0e7a68;
  --teal-soft: #e1f1ec;
  --moss: #526b3d;
  --violet: #6d54b8;
  --rose: #a84f72;
  --rail: #15140f;
  --rail-2: #1e1d16;
  --rail-line: #333027;
  --rail-ink: #f5f1e7;
  --rail-muted: #a39c8d;
  --radius: 12px;
  --radius-sm: 8px;
  --radius-lg: 18px;
  --shadow: 0 18px 55px -34px rgba(23, 22, 17, .42);
  --shadow-soft: 0 2px 0 rgba(23, 22, 17, .03);
  --font: "Manrope", "Segoe UI", system-ui, sans-serif;
  --mono: "IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
  --rail-w: 248px;
  --topbar-h: 64px;
}
```

### Palette roles

| Role | Use in the interface |
| --- | --- |
| **Paper** · `--paper` | Main canvas and top bar. A warm neutral behind the working panels. |
| **Raised paper** · `--paper-2` | Dialogs, right drawers, and hovered table rows. |
| **Panel** · `--surface` | Cards, week container, and regular controls. |
| **Quiet surface** · `--surface-2` | Segmented tracks, timetable headings, disabled fields, and muted tags. |
| **White** · `#fff` | Editable inputs, available timetable cells in the availability painter, and selected segmented controls. |
| **Ink** · `--ink`, `--ink-2` | Primary text and secondary dark labels. |
| **Muted** · `--muted` | Supporting copy, secondary metadata, and quiet labels. |
| **Warm border** · `--line`, `--line-strong` | Subtle panel and row separation, with the stronger line around fields and boundaries. |
| **Cobalt** · `--cobalt`, `--cobalt-dark`, `--cobalt-soft` | Primary action, hover, links, keyboard focus, informational surfaces, and active tabs. |
| **Signal lime** · `--signal` | Active item in the dark rail, success glyphs on dark toasts, and toast actions. Use dark text over lime. |
| **Coral** · `--coral`, `--coral-soft` | Destructive actions, mandatory blocks, and validation failures. |
| **Amber** · `--amber`, `--amber-soft` | Warnings, soft avoidance, and proposed changes. |
| **Teal** · `--teal`, `--teal-soft` | Success, preferred periods, suitable move targets, and lab sessions. |
| **Violet** · `--violet` | Online session accent paired with `#eee9fb`. |
| **Rail family** · `--rail`, `--rail-2`, `--rail-line`, `--rail-ink`, `--rail-muted` | Main sidebar, hover and semester controls, dark borders, light text, and muted dark-surface text. |

`--muted-2`, `--moss`, and `--rose` are defined in the current theme. The primary component treatments in this guide use the roles above.

### Type scale

**Manrope** is the interface font. Use **IBM Plex Mono** for times, code, and machine-readable input. Manrope is loaded as one variable font at weights **200–800**. IBM Plex Mono has separate **400**, **500**, and **600** assets. The supplied font files cover Latin text. Add a script-appropriate fallback if the next system needs other scripts.

| Use | Size and treatment |
| --- | --- |
| Body and most controls | 14px, line-height 1.5 |
| Page heading | 24px, bold heading, letter spacing −0.02em |
| Panel and overlay heading | 17px, bold heading, letter spacing −0.01em |
| Subheading | 14px, bold heading |
| Buttons, navigation, labels, and weekday controls | Usually 600. Weekday headings in the timetable use 700. |
| Table header and inline metadata | 12px, muted. Table headers stay on one line. |
| Small action | 13px, 600 |
| Status chip | 12px, 700 |
| Time column in the weekly grid | IBM Plex Mono, 11px |
| Time in the phone agenda | IBM Plex Mono, 12px |
| JSON editor | IBM Plex Mono, 13px, line-height 1.5 |
| Session card | 12px, line-height 1.3. Course code is bold at 12.5px. |

### Geometry and spacing

There is no strict spacing scale in the stylesheet. Use the established values around the components where they appear.

| Measure | Current value |
| --- | --- |
| Page rhythm | 16px vertical gaps between major regions |
| Shell inset | 24px horizontal, 22px top, 60px bottom |
| Panel | 18px padding, 12px internal gap, 1px warm border |
| Form | 14px row gap, 12px column gap, 5px from label to field |
| Toolbar | 8px wrapping gap |
| Standard controls | 36px minimum height |
| Small buttons and inline number fields | 30px minimum height |
| Icon buttons | 32px by 32px |
| Standard panel and semester control radius | 12px |
| Buttons, fields, and alerts radius | 8px |
| Modal radius | 18px |
| Status pills | 99px |
| Raised shadow | `0 18px 55px -34px rgba(23, 22, 17, .42)` |

## Application shell

- **Desktop frame.** Use a two-column grid with a **248px** rail and a main column that can shrink. The rail sits at the top of the viewport, has its own scroll, and uses 20px vertical and 14px horizontal padding.
- **Brand.** The mark is four 11px tiles in a 2×2 grid with 3px gaps and 3px tile corners. The first column is paper, the top-right tile is lime, and the bottom-right tile is cobalt. The wordmark uses 0.12em tracking. Use your own wordmark if you reuse the layout.
- **Semester control.** Put the semester and department beneath the brand on a dark surface with a thin rail border. Show a caret and ellipsize long names.
- **Navigation.** Use one line icon and a text label with an 11px gap. Each row has 10px vertical and 12px horizontal padding. Inactive items use muted rail text. Hover raises the text contrast. The active route is a solid lime row with dark text.
- **Top bar.** A 64px sticky paper band with a bottom border. Put the semester and current page on the left and global actions on the right. Workspace content is capped at 1560px.
- **Page header.** Place the title and short description at the left. Align the main task action at the right. Allow the group to wrap on small screens.
- **Panels and tabs.** Group working content in a warm bordered panel. Tabs use muted labels, a warm baseline, and a 2px cobalt underline for the active tab. Keep the tab strip horizontally scrollable.

The current Studio uses local **Phosphor** line icons through `ph ph-*` classes. Their base size is `1.1em`. Keep an accessible name on any icon-only control.

## Forms, tables, and views

### Buttons and form fields

- **Primary.** White lettering on cobalt. Hover uses darker cobalt. Use it for the main action in a form or panel.
- **Secondary.** Transparent or panel-colored with a warm border and ink text. Hover strengthens the border.
- **Destructive.** White lettering on coral. Give the confirmation a clear action label.
- **Input.** White fill, warm strong border, 8px corners, and 6px by 10px padding. Labels sit above the field. Disabled and read-only fields use the quiet surface.
- **Choice cards.** Thin bordered white cards with 11px padding. A selected radio card has a cobalt border and a pale cobalt fill.
- **Segmented controls.** A quiet track with 3px inset and 2px gaps. The active segment uses white fill, dark text, 6px corners, and a subtle shadow.
- **Data table.** Collapsed borders and 7px by 10px cell padding. Use a slightly stronger line below the header and a warm line between rows. Keep row actions aligned right; give wide tables their own horizontal scroll.

### Three reference compositions

| Screen | Layout to carry into another project |
| --- | --- |
| **Semester and data** | Centered modal with a simple heading, close icon, labeled form, stacked outlined actions, and a separated footer. Place the secondary close button before the cobalt save button. |
| **Add teacher** | Right drawer with a fixed heading and footer. Use a two-column identity row, a three-column role and limits row, then full-width settings and short helper text. |
| **Add allocation** | Same drawer as teacher setup. Pair related inputs in two columns. Give shared selections, room restrictions, and notes a full-width row. Use the same labels, field height, spacing, and footer layout as the teacher form. |

### Availability grid

Put the selectable list of people or resources in a **250px** column beside the main panel. The list stays sticky on desktop and wraps above the grid on narrower screens. The grid has a **620px** minimum width, a **52px** day column, **3px** cell spacing, and **38px** tall cells with **6px** corners.

| Availability state | Visual treatment |
| --- | --- |
| Available or unmarked | White fill, warm border |
| Cannot | Coral fill and white cross |
| Prefer not | `#f6dca4` fill, amber border, and a dash |
| Prefer | Teal fill and white check |
| Department closed | Diagonal warm-neutral stripes and a visible “Closed” label |

Use text in the accessible label as well as color and symbols. Fill by cell or by day and time headings when the interaction supports it.

### Weekly timetable

Use days as columns and start times as rows. The grid has a **660px** minimum width, a **66px** time column, a **38px** heading row, and period rows of at least **60px**. Sessions span the rows for their duration. If an invalid draft has overlaps, place them in separate lanes so each remains visible. The inspector sits in a sticky **270px** column on wide screens.

Session cards use a 2px external margin, 5px by 7px padding, 7px corners, and a 4px colored left edge. Lead with the course code and keep secondary room or instructor details quieter.

| State | Visual treatment |
| --- | --- |
| Theory | Cobalt left edge, pale cobalt background |
| Lab | Teal left edge, pale teal background |
| Online | Violet left edge, `#eee9fb` fill |
| Locked | Subtle diagonal ink stripes and lock indicator |
| Selected | Ink border and a 2px ink outline effect |
| Conflict | Coral border and pale coral background |
| Proposed move | Amber dashed inset outline and pale amber background |
| Valid target | Translucent teal with a dashed teal border |
| Unavailable target | Faint coral with a dashed border and a reason label |
| Institutional closure | Repeating neutral stripes and an on-cell label |

## Dialogs and feedback

Centered modals are **580px** wide by default, with a 12px viewport margin on each side when space is limited. The wide modal is capped at **860px**. A regular drawer is **600px** wide at most and is anchored to the right, with a height of 100dvh. The backdrop is `rgba(21, 20, 15, .45)`.

Use a fixed heading and action footer with 14px by 20px padding. Let only the middle content scroll, with 18px by 20px padding. Keep field-level problems next to the relevant form. Dialogs trap keyboard focus, close with Escape, and return focus to the opener.

| Feedback | Treatment |
| --- | --- |
| Informational | Pale cobalt, dark cobalt text for chips |
| Success | Pale teal, chip text `#0a5a4c` |
| Warning | Pale amber, chip text `#7a4f08` |
| Error | Pale coral, chip text `#9a3009` |
| Inactive | Quiet surface and muted text |
| Progress | Pale cobalt banner and a 16px spinner with a cobalt stroke |
| Toast | Dark rail background, light text, 12px corners, bottom-right placement. Lime marks success and `#ff9b73` marks an error. |

The active focus ring is 2px cobalt with a 2px offset. Retain visible text or icons for all meaningful states. The interface has a keyboard skip link. The rail and toast transitions use about 200ms. Honor reduced-motion preferences.

## Responsive behavior and print

| Width | Layout |
| --- | --- |
| Above 1150px | Timetable and inspector appear side by side. |
| 1150px and below | The inspector moves below the timetable. |
| 860px and below | The desktop rail becomes a slide-out drawer. Content uses a 12px horizontal inset. Forms, panel columns, and availability lists stack. |
| 640px and below | The timetable page shows a day-by-day agenda. The full grid remains available inside previews. Dense editing is designed for a larger screen. |
| Minimum layout width | 320px. Tables and painters scroll inside their existing frames when needed. |

Printable schedules use A4 landscape, 10mm margins, one timetable per page, and compact bordered tables. Use white paper, gray headings, and the light theory/lab colors. Print only the schedule, with no sidebar or editor controls.

## Reuse checklist

1. Load the local font assets and apply the variables before styling components.
2. Build the dark rail and paper top bar, then lay out the work area with the same spacing and border treatment.
3. Implement the shared form fields, action hierarchy, tabs, tables, modal, drawer, and status states.
4. Apply the timetable and availability treatments only where they express the new product’s data.
5. Compare a representative desktop screen, a form drawer, a dense table or timetable, and the phone layout. Check disabled, pending, conflict, hover, and keyboard focus states.

### Source files

- [Studio stylesheet](frontend/styles.css) for tokens, component styling, responsive breakpoints, and print.
- [Studio HTML](frontend/index.html) for the frame, navigation, and font preload.
- [Shared UI](frontend/js/ui.mjs) for dialogs, drawers, form errors, and toasts.
- [Weekly timetable markup](frontend/js/views/week-grid.mjs) for column sizing, duration spans, labels, and agenda layout.
- [Local fonts](frontend/vendor/fonts/) and [Phosphor icon assets](frontend/vendor/phosphor/) for reproducing the appearance offline.

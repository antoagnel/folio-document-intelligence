# Folio interface guide

The existing light workspace uses Inter Variable, Lucide, Tailwind 4 and shared CSS in [globals.css](frontend/app/globals.css). Keep the sidebar visually separate from the reading surface. Reserve teal for actions, selection and evidence. Pair severity and processing colors with words.

| Token group | Values and use |
| --- | --- |
| Ink and secondary text | #14283b and #53677a |
| Navigation and active accent | #102939 and #65e0c3 |
| Primary action and focus | #006e60 and #008675 |
| Canvas, paper and borders | #f5f8fa, white and #dbe4e9 |
| Success, warning, danger, information | #096647, #854b08, #ac3028, #315b92 |
| Text scale | 30 px page titles, 26 on phones, 17 section titles, 14 body, 13 tables, 12 captions, 31 KPI values |
| Layout | 244 px rail or 76 compact, 64 header or 56 narrow, 1430 maximum content width, 16–68 gutters |
| Surfaces | 14 px panel corners, 9 control corners, 22 panel padding or 16 on phones, fine edges and low shadow |
| Interaction | 150 ms state changes, 3 px focus ring, reduced motion override, sticky header below drawer |

Use shared Badge, Citation, Scope, Empty and Notice components. Keep numeric columns right aligned with tabular digits. Preserve field labels and button names when icons replace text. Confirmation for permanent deletion uses the browser dialog.

At 890 px and below the sidebar becomes a drawer. Escape closes it. At 720 px and below controls stack, row actions share a separate line and revision order follows the vertical reading order. Manage exposes columns hidden for space. Wide comparison tables scroll inside a keyboard-focusable region.

Design references include [Fluent navigation](https://fluent2.microsoft.design/components/web/react/core/nav/usage), [Notion sidebar controls](https://www.notion.com/help/navigate-with-the-sidebar) and [Vercel table guidance](https://vercel.com/geist/table).

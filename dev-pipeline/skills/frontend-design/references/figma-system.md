# Figma design system

Use this contract in draw, edit, restyle and system packets. Read the file's linked library first. For a local system, build variables, check contrast, define styles and component masters, then assemble screens. A linked library owns these definitions. Use its published assets, audit the screen bindings and report a missing library asset to its owner.

## Variables and contrast

Create two local collections.

| Collection | Structure | Use |
|---|---|---|
| Primitives, mode Value | neutral, direction accent, red, green, amber, blue. Use steps 50, 100, 200, 300, 400, 500, 600, 700, 800, 900, 950 plus neutral/0 for white. Place brand colours on the appropriate steps. Include alpha/black-8, -12, -16, -48. | Colour variables have empty scopes. |
| Primitives, numbers | space/0, 2, 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 and radius/none, xs, sm, md, lg, xl, full | Set space scopes GAP and WIDTH_HEIGHT and radius scope CORNER_RADIUS. Bind spacing and radii inside components. |
| Semantic, mode Light and Dark when designed | One role per shadcn/ui token. Each value in every mode aliases a colour in Primitives. | Set Web code syntax to `var(--<name>)`, replacing slashes with hyphens. Scope surfaces and borders to fills, strokes and effects, foreground roles to text/shape fills and strokes. |

Provide background/foreground. Give card, popover, muted, primary, secondary, accent and destructive their corresponding `-foreground` roles. Include border, input, ring and chart-1 through chart-5. Bind hover and pressed appearances to explicit `-hover` and `-active` roles for controls that use them. Include destructive-muted, success, warning, info and each status's `-muted`, plus border-strong, overlay, shadow-sm, shadow-md and shadow-lg. Name product-specific roles by surface, e.g. editor/selection.

Before composing a screen, resolve both ends of each pair in each mode. Compute relative luminance from linear sRGB and the ratio (lighter + 0.05)/(darker + 0.05). Composite translucent paint over its actual surface first. Compare unrounded ratios.

- Text needs 4.5:1. Check role foregrounds against their surfaces, including hover/pressed, muted text on card and background, and status text on card and its muted background.
- Field boundaries, icons and the visible focus ring need 3:1 on the adjacent surface. Decorative separators can use border. Use input or border-strong for a control boundary.
- In a new design try a darker existing step of the same ramp for a failed pair and recalculate in that mode. If dark mode requires the opposite polarity, choose a passing step from that ramp. Record the original and chosen step, background, both ratios and reason on Tokens. In system mode present each failing pair and wait for the owner's decision before changing its colour.

## Styles and Tokens

Use text styles `text-<size>/<Weight>`. The size/line-height pairs in px are xs 12/16, sm 14/20, base 16/24, lg 18/28, xl 20/28, 2xl 24/32 and 3xl 30/36. Use the direction's Cyrillic family and at most three weights (Regular, Medium, SemiBold). Describe each used style, e.g. «Inter Medium 14/20 — Tailwind text-sm». Apply the style to every text layer and bind its colour separately.

Create effect styles shadow/sm, shadow/md, shadow/lg with their Semantic colours. For focus/ring use two zero-blur spread shadows, an inner 2 px card spacer and an outer ring extending to 4 px, leaving 2 px of ring visible. Use variables for colour. Preserve legacy paint styles for existing consumers and use no new colour styles.

Build 🎨 Tokens from the definitions. Group swatches, labels and samples in Sections. Show each primitive scale, each role as «имя → примитив · hex», the text scale using real Russian UI strings, actual-size space and radius samples, the three shadows and focus ring. List contrast decisions with numbers. Regenerate the documentation when a referenced value or style changes.

## Component library

Use Sections on 🧩 Компоненты, ordered Icons, Actions, Inputs, Feedback, Navigation, Data display, Overlays, domain sections, Dialog content. Name each icon Icon/<lucide-name>, on a 24 px grid with 2 px stroke and a foreground binding. Place instances in icon slots.

| Component | Axes and composition |
|---|---|
| Button | `variant` = default, secondary, outline, ghost, destructive, destructive-outline, link. `size` = sm, md, lg, icon. `state` = default, hover, pressed, focus, disabled, loading. Draw the complete 7 × 4 × 6 matrix, with states across a row. |
| Input | Draw default, hover, focus, error, disabled, readonly. Let the field width stretch. |
| Field | Label, optional required mark, hint, control and error. Expose control as INSTANCE_SWAP for Input, Select or Textarea. |
| Dialog | Expose content as INSTANCE_SWAP. Provide each nested step as Dialog content/<шаг>. |

Expose every screen-editable string as TEXT, optional element as BOOLEAN and replaceable icon or nested component as INSTANCE_SWAP. Use code prop names, including variant, size and state. Combine these primitives into Checkbox, Select, Badge, Toast, Banner, Skeleton, Empty state, Menu item, table parts, Card and domain components as needed. Describe each set's purpose, usage, variants and states, role, ARIA behaviour and applicable UX-n references.

Use Semantic hover/active colours, focus/ring on keyboard focus, 50% opacity for disabled controls with a nearby reason. Keep readonly at full text contrast with a lock and muted background. Error includes an edge and text. Loading keeps the button label and width and shows a spinner.

## Screen hygiene and acceptance

- All visible solid fills and strokes on screens and components bind to Semantic or the linked library. Use text and effect styles. Meaningful images/gradients retain their content.
- Use auto layout except for frames composed entirely of shapes, empty dividers and explicitly named free canvases `холст: <что>`. Text on a canvas still needs a style. Name layers by their action or purpose.
- Use component instances and edit exposed properties. Never detach. Remove stray hidden layers on screens. Use only Sections at the top level of every pipeline-owned page, including the cover, directions and archive. Limit a migration to its named pages.
- Run ui-design/scripts/figma_audit.py after drawing. Save the returned evidence for the file and page IDs, send errors to the responsible builder and rerun. Notes stay visible in the register. Review component usage and visible states by screenshot as well: an existing arbitrary frame has no reliable detached-instance history.

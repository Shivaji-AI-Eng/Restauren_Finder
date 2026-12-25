---
name: "Tonight's Table - Dark Dining"
description: "A dark, late-night dining design system with crisp hairline borders, warm ivory typography, and a focused crimson accent."
---

## Overview

Tonight’s Table is a late-night dining companion designed for fast, confident restaurant discovery without visual clutter. The interface pairs deep charcoal-slate surfaces with warm ivory typography and a single warm crimson accent, evoking a quiet, well-lit dining room after dark. It relies strictly on typographic hierarchy, structured metadata, rating badges, and dish chips rather than photography or decorative chrome.

## Colors

The palette is strictly dark-mode, built around three stepped neutral surfaces (`#0B0D10` page ground, `#14181F` raised panels, `#1B212B` cards) separated by crisp `#2A3340` hairline borders. Warm ivory (`#F4F1EA`) carries primary copy and restaurant names, while muted slate (`#A8B0BD`) supports secondary metadata. A single warm crimson accent (`#E23744`, hover `#FF4D5A`) highlights primary actions, rating badges, and focus rings. Semantic banners use deep amber (`#2A2114` / `#F0C27A`) for relaxed-cuisine or fallback notices and deep rose (`#2A1518` / `#FF8A93`) for errors.

```yaml
colors:
  primary: "#E23744"
  on-primary: "#0D0D0D"
  primary-hover: "#FF4D5A"
  surface: "#0B0D10"
  on-surface: "#F4F1EA"
  surface-container-low: "#14181F"
  surface-container: "#1B212B"
  surface-container-high: "#232A36"
  on-surface-variant: "#A8B0BD"
  outline: "#495464"
  outline-variant: "#2A3340"
  warning: "#2A2114"
  on-warning: "#F0C27A"
  error: "#2A1518"
  on-error: "#FF8A93"
```

## Typography

A clean, modern sans-serif pairing balances editorial confidence with effortless scannability. **Alata** anchors display and section headings with geometric poise, while **Instrument Sans** delivers crisp legibility for form controls, restaurant metadata, dish chips, and AI explanations. **Source Code Pro** is reserved for tabular numeric readouts where needed.

```yaml
typography:
  display-lg:
    fontFamily: "Alata"
    fontSize: 40px
    fontWeight: 400
    lineHeight: 46px
    letterSpacing: -0.5px
  display-lg-mobile:
    fontFamily: "Alata"
    fontSize: 28px
    fontWeight: 400
    lineHeight: 34px
    letterSpacing: -0.25px
  headline-lg:
    fontFamily: "Alata"
    fontSize: 24px
    fontWeight: 400
    lineHeight: 30px
    letterSpacing: -0.2px
  headline-md:
    fontFamily: "Alata"
    fontSize: 20px
    fontWeight: 400
    lineHeight: 26px
    letterSpacing: 0px
  title-md:
    fontFamily: "Instrument Sans"
    fontSize: 18px
    fontWeight: 600
    lineHeight: 24px
    letterSpacing: -0.1px
  body-lg:
    fontFamily: "Instrument Sans"
    fontSize: 16px
    fontWeight: 400
    lineHeight: 24px
    letterSpacing: 0px
  body-md:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 400
    lineHeight: 21px
    letterSpacing: 0px
  label-lg:
    fontFamily: "Instrument Sans"
    fontSize: 14px
    fontWeight: 600
    lineHeight: 20px
    letterSpacing: 0.1px
  label-md:
    fontFamily: "Instrument Sans"
    fontSize: 13px
    fontWeight: 500
    lineHeight: 18px
    letterSpacing: 0.1px
  label-sm:
    fontFamily: "Instrument Sans"
    fontSize: 12px
    fontWeight: 500
    lineHeight: 16px
    letterSpacing: 0.2px
  mono-sm:
    fontFamily: "Source Code Pro"
    fontSize: 13px
    fontWeight: 600
    lineHeight: 18px
    letterSpacing: 0px
```

## Layout & Spacing

Desktop layouts center within a `1200px` max-width container inside a `1280px` viewport, using a sticky `360px` left-hand Preferences column and a fluid right-hand Recommendations column separated by `24px` gutters. Mobile (`390px`) stacks Preferences above Recommendations with `16px` horizontal padding and full-width, thumb-friendly controls. An `8px` base grid (with `4px` micro-steps) governs all internal padding and component gaps.

```yaml
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 20px
  2xl: 24px
  3xl: 32px
  4xl: 48px
```

## Elevation & Depth

Depth is achieved exclusively through stepped tonal surfaces (`#0B0D10` → `#14181F` → `#1B212B`) and `1px` hairline borders (`#2A3340`), with no heavy drop shadows. The hero section uses a subtle soft inner glow and faint radial ambient light behind the headline to establish atmosphere without distracting from the controls below.

## Shapes

Panels use generous `16px` to `20px` corners to frame the workspace, while nested cards, inputs, selects, and primary buttons step down to `12px` corners. Dish chips and rating badges use `8px` or pill (`9999px`) radii.

```yaml
rounded:
  sm: 8px
  md: 12px
  lg: 16px
  xl: 20px
  full: 9999px
```

## Motion & Micro-interaction

Interactions feel crisp and immediate. Hover, focus, and button transitions resolve in `120ms` using `ease-out`, while loading skeletons pulse quietly without jarring flashes. Focus states always display a visible `2px` `#E23744` ring.

```yaml
motion:
  interactive:
    duration: 120ms
    delay: 0ms
    timingFunction: ease-out
  surface-enter:
    duration: 200ms
    delay: 0ms
    timingFunction: cubic-bezier(0.2, 0, 0, 1)
```

## Voice & Content Strategy

Copy is direct, factual, and grounded in catalog attributes. It avoids marketing fluff, invented prices, or conversational filler. Sentence case is used across headings, form labels, buttons, and explanations. Ratings always format to two decimal places (e.g., `4.63`), estimated costs use tier labels (`Low (tier 1)`, `Medium (tier 2)`, `High (tier 3)`), and error or empty states always state what happened and how to adjust the form.

## Components

Component implementations live as individual HTML sticker sheet files in
`components/`. Each file contains the canonical, styled HTML components with
`<!-- COMPONENT: name -->` comment markers. Read each file before use.

- **Banner** → `@components/banner.html` — `banner-info`, `banner-with-action`, `banner-dismissible`
- **Button** → `@components/button.html` — `button-primary`, `button-icon`, `button-with-icon`
- **Card** → `@components/card.html` — `card-elevated`, `card-action`, `card-interactive`, `card-interactive-2`
- **Chip** → `@components/chip.html` — `chip-action`, `chip-input`, `chip-with-icon`
- **Select** → `@components/select.html` — `select-native`, `select-custom`
- **Slider** → `@components/slider.html` — `slider-continuous`, `slider-discrete`, `slider-range`

## Do's and Don'ts

- **Do** keep every screen strictly dark-themed using the stepped neutral surfaces and `#2A3340` hairline borders.
- **Do** use `tabular-nums` on ratings, character counts, slider readouts, and delivery minutes.
- **Do** preserve all catalog-only facts (no photos, addresses, maps, login, cart, checkout, or rupee prices).
- **Don't** use heavy drop shadows, neon glow blobs, purple gradients, or Zomato branding.

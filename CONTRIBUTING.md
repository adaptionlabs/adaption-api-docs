# Contributing

Thank you for helping improve the Adaption documentation.

## What to change

Most contributions belong in:

- `src/content/docs/` for guides, tutorials, and examples
- `astro.config.ts` for sidebar navigation
- `src/components/`, `src/styles/`, or `theme.css` for site presentation

API reference pages are generated from `spec/openapi.json` and
`spec/openapi.stainless.yml`. Both files arrive through an automated sync from
the API source; do not edit them or the generated pages here. If the reference
is wrong, open an issue naming the endpoint and what it should say.

## Set up the site

You need Node.js 22.12 or newer and [pnpm](https://pnpm.io/).

```sh
pnpm install
pnpm dev
```

The development site runs at [localhost:4321](http://localhost:4321/).

## Authoring documentation

- Write documentation as MDX in `src/content/docs/`.
- Include clear `title` and `description` frontmatter.
- Prefer short sections, direct language, and examples readers can run.
- Use relative links for repository files and root-relative links for docs
  pages.
- External HTTP links open in a new tab by default. To keep one in the current
  tab, write it as `<a href="https://example.com" data-same-tab>Example</a>`.
- Update the sidebar in `astro.config.ts` when a new page should appear in the
  main navigation.
- Never include real API keys, credentials, customer data, or other secrets.

Python examples are checked against the published `adaption` package. If you
have [uv](https://docs.astral.sh/uv/) installed, run:

```sh
uv run --no-project --with adaption --with mypy \
  python3 scripts/check_snippets.py
```

If you change the snippet checker, also run its regression tests. They type-check
small examples without making API requests:

```sh
uv run --no-project --with adaption --with mypy \
  python3 scripts/test_check_snippets.py
```

You can enable the same check as a pre-push hook once per clone:

```sh
git config core.hooksPath .githooks
```

## Social preview images

Every page gets a 1200×630 link-preview card, rendered at build time to
`/og/<page>.png` and referenced from the page's `og:image` tag. The card shows
the page's sidebar section, its `title`, and its `description` (cut off past
about 150 characters), so write a description that reads well on its own. To
change the card design, edit `src/og/render.ts`; to label a new top-level
section, edit `src/og/sections.ts`.

## Submit a pull request

1. Fork the repository and create a focused branch.
2. Make and preview your changes locally.
3. Format the repository with `pnpm format`.
4. Validate Python snippets when your change includes them.
5. Build the complete site with `pnpm build`.
6. Check links with `python3 scripts/check_links.py <changed .mdx files>`.
7. Open a pull request that explains what changed and why.

Before submitting, confirm that:

- links and code examples are accurate;
- new pages are reachable and included in navigation when appropriate;
- formatting and the production build pass; and
- the change contains no credentials or generated build output.

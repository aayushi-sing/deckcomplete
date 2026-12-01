This is a [Next.js](https://nextjs.org) project bootstrapped with [`create-next-app`](https://nextjs.org/docs/app/api-reference/cli/create-next-app).

## Getting Started

First, run the development server:

```bash
npm run dev
# or
yarn dev
# or
pnpm dev
# or
bun dev
```

Open [http://localhost:3000](http://localhost:3000) with your browser to see the result.

You can start editing the page by modifying `app/page.tsx`. The page auto-updates as you edit the file.

This project uses [`next/font`](https://nextjs.org/docs/app/building-your-application/optimizing/fonts) to automatically optimize and load [Geist](https://vercel.com/font), a new font family for Vercel.

## Learn More

To learn more about Next.js, take a look at the following resources:

- [Next.js Documentation](https://nextjs.org/docs) - learn about Next.js features and API.
- [Learn Next.js](https://nextjs.org/learn) - an interactive Next.js tutorial.

You can check out [the Next.js GitHub repository](https://github.com/vercel/next.js) - your feedback and contributions are welcome!

## Deploy on Vercel

The easiest way to deploy your Next.js app is to use the [Vercel Platform](https://vercel.com/new?utm_medium=default-template&filter=next.js&utm_source=create-next-app&utm_campaign=create-next-app-readme) from the creators of Next.js.

Check out our [Next.js deployment documentation](https://nextjs.org/docs/app/building-your-application/deploying) for more details.

## DeckComplete deployment settings

The frontend runs on Vercel and sends collection text directly to the FastAPI
backend on Render. These instructions describe configuration; they do not mean
a deployment has been verified. All domains below are fictional examples.

### Vercel frontend

In the project's Settings, under Build and Deployment:

- Set the Framework Preset to **Next.js**.
- Set the Root Directory to **frontend**.
- Select **24.x** for Node.js Version. Vercel manages minor and patch updates;
  check the build logs to confirm Node is at least 24.15.0, as required by jsdom.
- Leave Install Command, Build Command, and Output Directory at the Next.js
  framework defaults.

Set `NEXT_PUBLIC_API_URL` in Vercel's **Production** environment to the Render
backend's HTTPS base URL, for example `https://backend.example.com`. Do not append
`/match`; the API client appends it. A trailing slash is removed by the client.
This value is public browser configuration, not a place for keys or secrets.

Next.js embeds `NEXT_PUBLIC_` values during the build. Redeploy after changing
the value. If it is missing or empty, the client falls back to
`http://127.0.0.1:8000`, which is for local development and will not connect a
visitor to the Render backend.

### Render backend

Set `CORS_ORIGINS` in the Render service's environment to **only the Vercel
production origin**, for example `https://frontend.example.com`. Use the scheme
and hostname (plus a port if applicable), without a path, query, or fragment.
A trailing slash is tolerated. Wildcards are rejected.

Restart or redeploy the backend after changing this value; it is read at startup.
When `CORS_ORIGINS` is unset, local runs default to `http://localhost:3000`.
An explicitly empty value allows no origins. The app reads process environment
variables; it does not automatically load a local `.env` file.

Production configuration replaces the localhost default. Although the backend
supports comma-separated origins, this deployment setup permits only the
production origin. Preview URLs and alternate domains will not be allowed to
call the backend. Changing deployment URLs therefore requires reviewing the
configured origin; no wildcard preview access is enabled.

### Verification

The GitHub Actions workflow runs backend tests and, separately, frontend
`npm ci`, `npm test`, `npm run lint`, and `npm run build`. Frontend CI uses Node
24.22.3 and requires no deployed API or secrets. A build may need internet access
to download the generated starter's Google Fonts.

After deployment, use the production page to submit a collection and confirm
the browser's `/match` request reaches Render without a CORS error. Check error
and retry behavior as well. If the backend has no decklists loaded, the expected
response is “No decks loaded yet.” This does not mean the collection is empty.
CI success alone does not verify a deployed browser connection or gate Vercel's
deployment automatically.

References: [Vercel build settings](https://vercel.com/docs/builds/configure-a-build),
[Vercel Node.js versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions),
[Vercel environment variables](https://vercel.com/docs/environment-variables), and
[Next.js environment variables](https://nextjs.org/docs/app/guides/environment-variables).

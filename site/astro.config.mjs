import process from "node:process";
import { satteri } from "@astrojs/markdown-satteri";
import mdx from "@astrojs/mdx";
import react from "@astrojs/react";
import { defineConfig } from "astro/config";

export default defineConfig({
  site: process.env.SITE_URL ?? "http://localhost:19301",
  base: process.env.SITE_BASE ?? "/",
  trailingSlash: "always",
  markdown: { processor: satteri({ features: { smartPunctuation: false } }) },
  integrations: [mdx(), react()],
  devToolbar: { enabled: false },
});

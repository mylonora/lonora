// Public settings the static pages and the app need: the Turnstile site key, and what sign-in with
// Google and Telegram is shown with (the operator's public settings, _lib/operator.js). All public by design.
import { json } from "../_lib/core.js";
import { publishedSettings } from "../_lib/operator.js";

export async function onRequestGet({ env }) {
  return json({ turnstile_site_key: env.TURNSTILE_SITE_KEY || null, ...(await publishedSettings(env)) });
}

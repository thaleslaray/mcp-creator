// Busca de tools para o teste "o Claude acha as funções?". Só usa tools/list do servidor real; nunca chama tools/call.
//   node scripts/discovery_cli.mjs search "<consulta>"
import { start } from "./rpc.mjs";
const [cmd, q = ""] = process.argv.slice(2);
if (cmd !== "search") { console.log("use: search <consulta>   (este servidor não tem 'categories')"); process.exit(1); }
const s = start({}); await s.discover();
const tools = (await s.req("tools/list", {})).result.tools; s.close();
const norm = (x) => x.toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const words = norm(q).split(/[^a-z0-9]+/).filter((w) => w.length > 2);
const scored = tools.map((t) => { const hay = norm(t.name.replace(/_/g, " ") + " " + t.description); return { t, sc: words.reduce((a, w) => a + (hay.includes(w) ? 1 : 0), 0) }; })
  .filter((x) => x.sc > 0).sort((a, b) => b.sc - a.sc).slice(0, 8);
console.log(scored.map((x) => `${x.t.name}: ${x.t.description.slice(0, 200)}`).join("\n") || "(nenhum resultado)");

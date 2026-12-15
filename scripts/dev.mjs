// Sobe backend (8000) + Vite (5173) com o MESMO token local, num único comando: npm run dev:tudo
import { spawn } from "node:child_process";
import { randomBytes } from "node:crypto";

const token = randomBytes(24).toString("base64url");
const win = process.platform === "win32";
const py = win ? ".\\.venv\\Scripts\\python.exe" : "./.venv/bin/python";

const back = spawn(py, ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"], {
  cwd: "backend",
  stdio: "inherit",
  env: { ...process.env, ARCA_SCANNER_TOKEN: token },
});
const front = spawn(win ? "npx.cmd" : "npx", ["vite", "--port", "5173", "--strictPort"], {
  stdio: "inherit",
  shell: win,
  env: { ...process.env, VITE_SCANNER_TOKEN: token },
});

const encerrar = () => { back.kill(); front.kill(); };
process.on("SIGINT", encerrar);
back.on("exit", (c) => { console.error(`Backend encerrou (${c}).`); front.kill(); });
front.on("exit", () => back.kill());

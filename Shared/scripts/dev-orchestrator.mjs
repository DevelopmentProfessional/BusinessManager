import { networkInterfaces } from "node:os";
import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(fileURLToPath(new URL("../..", import.meta.url)));
const python = resolve(root, ".venv", "Scripts", "python.exe");
const companyApiUrl = process.env.COMPANY_MANAGER_API_URL || "http://localhost:8002/api/v1";
const useRemoteCompanyApi = /^https?:\/\//.test(companyApiUrl) && !companyApiUrl.includes("localhost");
const baseEnv = { ...process.env };
for (const envPath of [resolve(root, ".env"), resolve(root, "staff-api", ".env"), resolve(root, "client-api", ".env")]) {
  if (!existsSync(envPath)) continue;
  for (const line of readFileSync(envPath, "utf8").split(/\r?\n/)) {
    const match = line.match(/^\s*([^#=\s]+)\s*=\s*(.*)\s*$/);
    if (match) baseEnv[match[1]] = match[2].replace(/^(['"])(.*)\1$/, "$2");
  }
}
const selection = new Set((process.argv[2] || "123").split("").filter((value) => "123".includes(value)));
const children = [];

const lanAddress = Object.values(networkInterfaces())
  .flat()
  .find((entry) => entry && entry.family === "IPv4" && !entry.internal)?.address || "localhost";

const commands = {
  staffApi: [python, ["-m", "uvicorn", "main:app", "--reload", "--host", "0.0.0.0", "--port", "8000"], resolve(root, "staff-api")],
  staffPortal: ["npm.cmd", ["run", "dev", "--", "--host", "0.0.0.0", "--port", "5173"], resolve(root, "staff-portal")],
  clientApi: [python, ["-m", "uvicorn", "main:app", "--reload", "--host", "0.0.0.0", "--port", "8001"], resolve(root, "client-api")],
  clientPortal: ["npm.cmd", ["run", "dev", "--", "--host", "0.0.0.0", "--port", "5174"], resolve(root, "client-portal")],
  companyApi: [python, ["-m", "uvicorn", "main:app", "--reload", "--host", "0.0.0.0", "--port", "8002"], resolve(root, "company-api")],
  companyPortal: ["npm.cmd", ["run", "dev", "--", "--host", "0.0.0.0", "--port", "5175"], resolve(root, "company-portal")],
};

const selectedCommands = [];
if (selection.has("1")) selectedCommands.push("staffApi", "staffPortal");
if (selection.has("2")) selectedCommands.push("clientApi", "clientPortal");
if (selection.has("3")) {
  if (!useRemoteCompanyApi) selectedCommands.push("companyApi");
  selectedCommands.push("companyPortal");
}

if (selectedCommands.length === 0) {
  console.error("Choose one or more targets: 1=Staff, 2=Client, 3=Company. Example: npm run dev 13");
  process.exit(1);
}

const envFor = (name) => {
  const env = { ...baseEnv };
  if (name === "clientPortal") env.VITE_CLIENT_API_URL = "http://localhost:8001/api/client";
  if (name === "companyPortal") env.VITE_API_URL = companyApiUrl;
  return env;
};

const start = (name) => {
  const [command, args, cwd] = commands[name];
  const child = spawn(command, args, {
    cwd,
    env: envFor(name),
    stdio: "inherit",
    shell: command.endsWith(".cmd"),
  });
  children.push(child);
  child.on("exit", (code, signal) => {
    if (code && !signal) console.error(`${name} exited with code ${code}.`);
  });
};

console.log("Selected local applications:");
if (selection.has("1")) console.log(`Staff   : https://${lanAddress}:5173  (localhost: https://localhost:5173)`);
if (selection.has("2")) console.log(`Client  : http://${lanAddress}:5174   (localhost: http://localhost:5174)`);
if (selection.has("3")) {
  console.log(`Company : http://${lanAddress}:5175   (localhost: http://localhost:5175)`);
  console.log(`          API: ${companyApiUrl}${useRemoteCompanyApi ? " (remote)" : " (local)"}`);
}
console.log("");

for (const name of selectedCommands) start(name);

const stop = () => {
  for (const child of children) {
    if (!child.killed) child.kill();
  }
};

process.on("SIGINT", () => {
  stop();
  process.exit(0);
});
process.on("SIGTERM", () => {
  stop();
  process.exit(0);
});

import { api, ApiError } from "./api";

export interface RunResult {
  ok: boolean;
  output: string;
  outcome?: string; // the name of a result code the command declares ("WAITS"); empty after a plain success
}

interface Job {
  state: string;
  output?: string;
  error?: string;
  exit_code?: number | null;
  outcome?: string | null;
}

const RETRY_MS = 2000; // the job runs on while the daemon does not answer
const LOST_MS = 30000;

const sleep = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

// Every command runs as a background job: the reply is immediate and the output is polled,
// so a long command never holds an HTTP request open.
export async function runCommand(
  command: string,
  argv: string[],
  onOutput?: (text: string) => void,
  secrets: Record<string, string> = {},
): Promise<RunResult> {
  try {
    return await followed(command, { argv, ...secrets }, onOutput);
  } catch (failure) {
    // a refusal (not your role) or a lost connection is the command's result: a form shows it
    return { ok: false, output: (failure as Error).message };
  }
}

async function followed(
  command: string,
  args: Record<string, unknown>,
  onOutput?: (text: string) => void,
): Promise<RunResult> {
  const started = await api<{ ok?: boolean; error?: string; job?: { id: string } }>(
    "/api/v1/rpc",
    { method: "POST", body: { command, args, background: true } },
  );
  if (!started.ok || !started.job) return { ok: false, output: started.error ?? "refused" };
  for (;;) {
    const job = await jobState(started.job.id);
    if (job.state === "running" || job.state === "cancelling") {
      onOutput?.(job.output ?? "");
      await sleep(500);
      continue;
    }
    const text = `${job.output ?? ""}${job.error ?? ""}` || "(no output)";
    return { ok: job.state === "done", output: text, outcome: job.outcome ?? "" };
  }
}

// one failed request is not the end of a job: ask for half a minute before giving up. A daemon that
// answers and does not know the job, or the person, will not know them later either.
async function jobState(id: string): Promise<Job> {
  const since = Date.now();
  for (;;) {
    try {
      return await api<Job>(`/api/v1/jobs?id=${encodeURIComponent(id)}`);
    } catch (failure) {
      const status = failure instanceof ApiError ? failure.status : 0;
      const final = status >= 400 && status < 500 && status !== 429;
      if (final || Date.now() - since > LOST_MS) throw failure;
      await sleep(RETRY_MS);
    }
  }
}

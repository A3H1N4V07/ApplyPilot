import type { IconName } from "./icons";

/* The four agents, shared by the landing page, dashboard and navigation. */
export type AgentInfo = {
  id: string; path: string; name: string; short: string; icon: IconName; color: string;
  blurb: string; needs: ("resume" | "ai" | "extension" | "gmail")[]; steps: string[];
};

export const AGENTS: AgentInfo[] = [
  {
    id: "jobs", path: "/jobs", name: "Job Application Agent", short: "Job applications", icon: "jobs", color: "mint",
    blurb: "Paste an application link. It reads every field, fills it from your résumé, uploads your CV and submits after your review.",
    needs: ["resume", "extension"], steps: ["Reads the form", "Matches your résumé", "Drafts answers", "Fills & submits"],
  },
  {
    id: "forms", path: "/forms", name: "Google Forms Agent", short: "Google Forms", icon: "forms", color: "blue",
    blurb: "Paste a Google Form link. It walks every section in your signed-in browser and submits after one review screen.",
    needs: ["resume", "extension"], steps: ["Opens your form", "Scans sections", "Fills answers", "Reviews & submits"],
  },
  {
    id: "email", path: "/email", name: "Email Agent", short: "Email applications", icon: "email", color: "amber",
    blurb: "Give a recruiter, company and role. It picks your template for that role, attaches your résumé and sends it from your Gmail.",
    needs: ["resume", "gmail"], steps: ["Picks role template", "Fills company & role", "Attaches résumé", "Sends via Gmail"],
  },
  {
    id: "answers", path: "/answers", name: "Answer Agent", short: "Answer assistant", icon: "answers", color: "violet",
    blurb: "Paste application questions. It reads your résumé and writes a ready-to-paste answer to each one.",
    needs: ["resume", "ai"], steps: ["Reads your résumé", "Understands the question", "Writes the answer"],
  },
];

export const NEEDS_LABEL = { resume: "Résumé", ai: "AI key", extension: "Browser extension", gmail: "Gmail" } as const;

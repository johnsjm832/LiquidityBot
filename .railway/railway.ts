import { defineRailway, project, service } from "railway/iac";

// For repository-only sandboxes. Never apply a test stack to the running service.
export const partial = "research-lab";
export default defineRailway((ctx) => {
  if (ctx.command === "apply") throw new Error("Sandbox only");
  const replay = service("replay", {
    build: { builder: "DOCKERFILE", dockerfilePath: "research_lab/Dockerfile" },
    start: "sh research_lab/check.sh",
  });
  return project("liquiditybot-research", { resources: [replay] });
});

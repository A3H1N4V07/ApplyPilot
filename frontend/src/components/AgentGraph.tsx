import { Icon, IconName } from "../icons";

/* The hero diagram: your résumé is the shared memory; four agents work from it; you approve. */
const NODES: { x: number; y: number; color: string; icon: IconName; title: string; sub: string; delay: string }[] = [
  { x: 20, y: 56, color: "mint", icon: "jobs", title: "Job Agent", sub: "fills applications", delay: "0s" },
  { x: 450, y: 56, color: "blue", icon: "forms", title: "Forms Agent", sub: "fills Google Forms", delay: "0.6s" },
  { x: 20, y: 300, color: "amber", icon: "email", title: "Email Agent", sub: "role-based outreach", delay: "1.2s" },
  { x: 450, y: 300, color: "violet", icon: "answers", title: "Answer Agent", sub: "writes your answers", delay: "1.8s" },
];
const HUB = { x: 320, y: 210 };

export default function AgentGraph() {
  return (
    <svg className="graph" viewBox="0 0 640 420" role="img" aria-label="Four agents sharing one résumé profile, with you approving each result">
      {NODES.map(node => {
        const cx = node.x + 85, cy = node.y + 33;
        return (
          <g key={node.title} className={"c-" + node.color}>
            <line className="graph-line" x1={HUB.x} y1={HUB.y} x2={cx} y2={cy} />
            <circle className="graph-dot" r="3.5">
              <animateMotion dur="3.2s" begin={node.delay} repeatCount="indefinite" path={`M${HUB.x} ${HUB.y} L${cx} ${cy}`} />
            </circle>
            <rect className="graph-node" x={node.x} y={node.y} width="170" height="66" rx="14" />
            <g transform={`translate(${node.x + 14}, ${node.y + 24})`} style={{ color: "var(--a)" }}><Icon name={node.icon} size={18} /></g>
            <text className="title" x={node.x + 42} y={node.y + 30}>{node.title}</text>
            <text className="sub" x={node.x + 42} y={node.y + 48}>{node.sub}</text>
          </g>
        );
      })}
      <g className="c-mint">
        <line className="graph-line" x1={HUB.x} y1={HUB.y} x2={HUB.x} y2="34" />
        <line className="graph-line" x1={HUB.x} y1={HUB.y} x2={HUB.x} y2="386" />
        <rect className="graph-node" x="250" y="4" width="140" height="34" rx="17" />
        <text className="sub" x="320" y="25" textAnchor="middle">AI model</text>
        <rect className="graph-node" x="250" y="384" width="140" height="34" rx="17" />
        <text className="sub" x="320" y="405" textAnchor="middle">You approve ✓</text>
      </g>
      <circle className="graph-halo" cx={HUB.x} cy={HUB.y} r="52" />
      <circle className="graph-hub" cx={HUB.x} cy={HUB.y} r="52" />
      <g transform={`translate(${HUB.x - 11}, ${HUB.y - 30})`} style={{ color: "#a9d9c4" }}><Icon name="file" size={22} /></g>
      <text className="title" x={HUB.x} y={HUB.y + 14} textAnchor="middle">Your résumé</text>
      <text className="sub" x={HUB.x} y={HUB.y + 30} textAnchor="middle">shared profile</text>
    </svg>
  );
}

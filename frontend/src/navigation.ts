import {
  AtSign, FilePlus2, FileText, FolderOpen, Globe, Image, LayoutDashboard, Network, NotebookText,
  Search, Settings, Share2, type LucideIcon,
} from "lucide-react";

export interface Destination {
  path: string;
  label: string;
  icon: LucideIcon;
  /** Set while the section does not exist yet. */
  planned?: { stage: number; summary: string; module?: string };
}

export const destinations: Destination[] = [
  { path: "/", label: "Dashboard", icon: LayoutDashboard },
  { path: "/new", label: "New investigation", icon: FilePlus2, planned: { stage: 2,
    summary: "Describe what you want to find out, add a starting point such as a domain, and review the plan before anything runs." } },
  { path: "/investigations", label: "Investigations", icon: FolderOpen, planned: { stage: 2,
    summary: "Everything you have started, with its progress and the evidence found so far." } },
  { path: "/images", label: "Images", icon: Image, planned: { stage: 4, module: "images",
    summary: "What a photo shows, and the details stored inside it." } },
  { path: "/usernames", label: "Usernames", icon: AtSign, planned: { stage: 5, module: "usernames",
    summary: "Where a username appears publicly. For your own accounts or authorized work." } },
  { path: "/network", label: "IP addresses", icon: Network, planned: { stage: 2, module: "network",
    summary: "Which provider an internet address belongs to, and its reputation." } },
  { path: "/domains", label: "Domains", icon: Globe, planned: { stage: 2, module: "domains",
    summary: "Who runs a website address, and what is connected to it." } },
  { path: "/web", label: "Websites", icon: Search, planned: { stage: 5, module: "web",
    summary: "Public pages and documents about a topic, compared side by side." } },
  { path: "/documents", label: "Documents", icon: FileText, planned: { stage: 4, module: "documents",
    summary: "Names, dates and topics across your files." } },
  { path: "/graph", label: "Connections", icon: Share2, planned: { stage: 6,
    summary: "A map of how findings relate. Every line leads to the evidence behind it." } },
  { path: "/reports", label: "Reports", icon: NotebookText, planned: { stage: 3,
    summary: "Finished reports with sources and confidence levels, ready to save as PDF." } },
  { path: "/settings", label: "Settings", icon: Settings },
];

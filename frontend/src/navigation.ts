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
  { path: "/new", label: "New investigation", icon: FilePlus2 },
  { path: "/investigations", label: "Investigations", icon: FolderOpen },
  { path: "/images", label: "Images", icon: Image },
  { path: "/usernames", label: "Usernames", icon: AtSign },
  { path: "/network", label: "IP addresses", icon: Network },
  { path: "/domains", label: "Domains", icon: Globe },
  { path: "/web", label: "Websites", icon: Search },
  { path: "/documents", label: "Documents", icon: FileText },
  { path: "/graph", label: "Connections", icon: Share2, planned: { stage: 6,
    summary: "A map of how findings relate. Every line leads to the evidence behind it." } },
  { path: "/reports", label: "Reports", icon: NotebookText },
  { path: "/settings", label: "Settings", icon: Settings },
];

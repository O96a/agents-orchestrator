"use client";

/**
 * components/Sidebar.tsx — Collapsible navigation sidebar.
 * Phase 5, Task 5.15
 */

import { useState, useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  LayoutDashboard,
  Bot,
  Activity,
  MessageSquare,
  Settings,
  Users,
  GitBranch,
  ChevronLeft,
  ChevronRight,
  LogOut,
  Moon,
  Sun,
  Hammer,
  BarChart3,
  FileCode,
  Zap,
  Puzzle,
  ClipboardList,
} from "lucide-react";
import { useTheme } from "next-themes";
import { useAuth } from "@/hooks/useAuth";

const NAV_ITEMS = [
  { href: "/", label: "Overview", icon: LayoutDashboard },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/agents/compare", label: "Model Compare", icon: Zap },
  { href: "/metrics", label: "Metrics", icon: Activity },
  { href: "/metrics/history", label: "Metrics History", icon: BarChart3 },
  { href: "/orchestrator", label: "Orchestrator", icon: MessageSquare },
  { href: "/pipelines", label: "Pipelines", icon: GitBranch },
  { href: "/pipelines/builder", label: "DAG Builder", icon: Hammer },
  { href: "/templates", label: "Templates", icon: FileCode },
  { href: "/templates/editor", label: "Template Editor", icon: FileCode },
  { href: "/plugins", label: "Plugins", icon: Puzzle },
  { href: "/audit", label: "Audit Log", icon: ClipboardList },
  { href: "/settings", label: "Settings", icon: Settings },
  { href: "/users", label: "Users", icon: Users },
];

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const pathname = usePathname();
  const { theme, setTheme } = useTheme();
  const { user, logout } = useAuth();

  // Persist collapsed state
  useEffect(() => {
    const stored = localStorage.getItem("sidebar-collapsed");
    if (stored === "true") setCollapsed(true);
  }, []);

  const handleToggle = () => {
    const next = !collapsed;
    setCollapsed(next);
    localStorage.setItem("sidebar-collapsed", String(next));
  };

  return (
    <aside
      className={`
        flex flex-col h-screen bg-gray-900 border-r border-gray-800
        transition-all duration-300 shrink-0
        ${collapsed ? "w-14" : "w-56"}
      `}
    >
      {/* Logo / Brand */}
      <div className={`flex items-center gap-2 px-3 h-14 border-b border-gray-800 ${collapsed ? "justify-center" : ""}`}>
        <span className="text-blue-400 text-xl font-bold font-mono shrink-0">⚡</span>
        {!collapsed && (
          <span className="text-white font-semibold text-sm truncate">Agentic Lab</span>
        )}
      </div>

      {/* Navigation */}
      <nav className="flex-1 py-3 overflow-y-auto">
        {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
          const active = pathname === href || (href !== "/" && pathname.startsWith(href));
          return (
            <Link
              key={href}
              href={href}
              title={collapsed ? label : undefined}
              className={`
                flex items-center gap-3 px-3 py-2.5 mx-2 rounded-lg mb-0.5
                text-sm transition-colors
                ${active
                  ? "bg-blue-600 text-white"
                  : "text-gray-400 hover:text-white hover:bg-gray-800"
                }
                ${collapsed ? "justify-center" : ""}
              `}
            >
              <Icon size={16} className="shrink-0" />
              {!collapsed && <span className="truncate">{label}</span>}
            </Link>
          );
        })}
      </nav>

      {/* Bottom controls */}
      <div className="border-t border-gray-800 py-2">
        {/* Theme toggle */}
        <button
          onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
          title="Toggle theme"
          className={`
            flex items-center gap-3 px-3 py-2.5 mx-2 rounded-lg
            text-sm text-gray-400 hover:text-white hover:bg-gray-800 transition-colors w-[calc(100%-1rem)]
            ${collapsed ? "justify-center" : ""}
          `}
        >
          {theme === "dark" ? <Sun size={16} className="shrink-0" /> : <Moon size={16} className="shrink-0" />}
          {!collapsed && <span>Theme</span>}
        </button>

        {/* User info + logout */}
        {user && (
          <button
            onClick={logout}
            title="Log out"
            className={`
              flex items-center gap-3 px-3 py-2.5 mx-2 rounded-lg
              text-sm text-gray-400 hover:text-red-400 hover:bg-gray-800 transition-colors w-[calc(100%-1rem)]
              ${collapsed ? "justify-center" : ""}
            `}
          >
            <LogOut size={16} className="shrink-0" />
            {!collapsed && <span className="truncate">Log out</span>}
          </button>
        )}

        {/* Collapse toggle */}
        <button
          onClick={handleToggle}
          title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          className={`
            flex items-center gap-3 px-3 py-2.5 mx-2 rounded-lg
            text-sm text-gray-500 hover:text-white hover:bg-gray-800 transition-colors w-[calc(100%-1rem)]
            ${collapsed ? "justify-center" : ""}
          `}
        >
          {collapsed ? <ChevronRight size={16} /> : <ChevronLeft size={16} />}
          {!collapsed && <span className="text-xs">Collapse</span>}
        </button>
      </div>
    </aside>
  );
}

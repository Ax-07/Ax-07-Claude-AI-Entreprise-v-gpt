// Adaptation du registre shadcn/ui Base UI (MIT), voir THIRD_PARTY_SHADCN_LICENSE.md.
// Sous-ensemble sans cookie, sans style inline, sans Sheet/Tooltip positionnés en JS.
// Le contrôle du mode compact est fourni par Zustand ; les liens sont des ancres natives.
import type * as React from "react"
import { cn } from "@/lib/utils"

function Sidebar({ className, collapsible = "icon", ...props }: React.ComponentProps<"aside"> & {
  collapsible?: "icon" | "none"
}) {
  return <aside data-slot="sidebar" data-collapsible={collapsible}
    className={cn("hq-sidebar bg-sidebar text-sidebar-foreground", className)} {...props} />
}

function SidebarHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="sidebar-header"
      data-sidebar="header"
      className={cn("cn-sidebar-header flex flex-col", className)}
      {...props}
    />
  )
}

function SidebarFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="sidebar-footer"
      data-sidebar="footer"
      className={cn("cn-sidebar-footer flex flex-col", className)}
      {...props}
    />
  )
}

function SidebarContent({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="sidebar-content"
      data-sidebar="content"
      className={cn(
        "cn-sidebar-content flex min-h-0 flex-1 flex-col overflow-auto ",
        className
      )}
      {...props}
    />
  )
}

function SidebarGroup({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="sidebar-group"
      data-sidebar="group"
      className={cn(
        "cn-sidebar-group relative flex w-full min-w-0 flex-col",
        className
      )}
      {...props}
    />
  )
}

function SidebarGroupContent({
  className,
  ...props
}: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="sidebar-group-content"
      data-sidebar="group-content"
      className={cn("cn-sidebar-group-content w-full", className)}
      {...props}
    />
  )
}

function SidebarMenu({ className, ...props }: React.ComponentProps<"ul">) {
  return (
    <ul
      data-slot="sidebar-menu"
      data-sidebar="menu"
      className={cn("cn-sidebar-menu flex w-full min-w-0 flex-col", className)}
      {...props}
    />
  )
}

function SidebarMenuItem({ className, ...props }: React.ComponentProps<"li">) {
  return (
    <li
      data-slot="sidebar-menu-item"
      data-sidebar="menu-item"
      className={cn("group/menu-item relative", className)}
      {...props}
    />
  )
}

function SidebarMenuButton({ className, isActive = false, ...props }: React.ComponentProps<"a"> & {
  isActive?: boolean
}) {
  return <a data-slot="sidebar-menu-button" data-sidebar="menu-button"
    data-active={isActive} aria-current={isActive ? "page" : undefined}
    className={cn("hq-nav-link", className)} {...props} />
}

export { Sidebar, SidebarHeader, SidebarFooter, SidebarContent, SidebarGroup,
  SidebarGroupContent, SidebarMenu, SidebarMenuItem, SidebarMenuButton }

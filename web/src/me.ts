import { createContext, useContext } from "react";

export type Role = "viewer" | "planner" | "integrator" | "admin";
export type Right = "view" | "plan" | "upload" | "connect" | "admin";
export interface Person { id: string; name: string; email: string | null; owner: boolean; may_make_workspaces: boolean; has_password: boolean; has_sso: boolean }
export interface Workspace { id: string; name: string; role: Role; rights: Right[]; personal: boolean }
export interface Session { person: Person | null; workspaces: Workspace[]; sso: string | null; setup: boolean }

export const ROLES: Record<Role, [string, string]> = {
  viewer: ["Viewer", "See plans and chats, and download them"],
  planner: ["Planner", "See everything, chat, and make and change plans"],
  integrator: ["Integrator", "See plans, and connect business systems"],
  admin: ["Admin", "Do everything, including members and the AI model"],
};

/** For use inside a sentence. */
export const may = (role: Role) => `you can ${ROLES[role][1][0].toLowerCase()}${ROLES[role][1].slice(1)}`;

export interface Me { person: Person; workspace: Workspace; workspaces: Workspace[]; sso: string | null; can: (right: Right) => boolean; reload: () => Promise<void> }
export const MeContext = createContext<Me | null>(null);
export function useMe(): Me {
  const me = useContext(MeContext);
  if (!me) throw new Error("Not signed in");
  return me;
}
/** A link inside the current workspace. */
export const useLink = () => {
  const { workspace } = useMe();
  return (path: string) => `#/w/${workspace.id}${path}`;
};

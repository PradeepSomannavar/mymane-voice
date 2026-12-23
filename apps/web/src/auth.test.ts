import { describe, expect, it } from "vitest";
import {
  normalizeTheme,
  resolveEmployeeTheme,
  type EmployeeProfile,
} from "./auth";

describe("per-employee theme resolution", () => {
  it("defaults to Light even when unset or invalid", () => {
    expect(normalizeTheme(undefined)).toBe("Light");
    expect(normalizeTheme("invalid")).toBe("Light");
    expect(resolveEmployeeTheme(null, undefined)).toBe("Light");
  });

  it("restores each employee's saved theme when switching accounts", () => {
    const asha: EmployeeProfile = {
      id: "e1",
      email: "asha@mymane.in",
      fullName: "Asha",
      role: "sales",
      department: "rentals",
      status: "active",
      themePreference: "Dark",
      methods: ["password"],
    };
    const pradeep: EmployeeProfile = {
      id: "e2",
      email: "pradeep@mymane.in",
      fullName: "Pradeep",
      role: "owner",
      department: "management",
      status: "active",
      themePreference: "System",
      methods: ["google_oidc", "password"],
    };
    expect(resolveEmployeeTheme(asha, "Light")).toBe("Dark");
    expect(resolveEmployeeTheme(pradeep, "Dark")).toBe("System");
    expect(resolveEmployeeTheme(null, "Light")).toBe("Light");
  });
});

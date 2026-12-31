import {
  act,
  cleanup,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Toaster, toast } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useMembersPage } from "./useMembersPage";

// Runs inside qontinui-web, through `scripts/vitest.cloud-control.config.mts`.

const mocks = vi.hoisted(() => ({
  // Stable references: the page reloads when any of these changes.
  auth: { user: { id: "user-1" }, loading: false },
  organization: {
    members: [],
    switchOrg: vi.fn(async () => {}),
    getMembers: vi.fn(async () => {}),
    inviteMember: vi.fn(),
    updateMemberRole: vi.fn(),
    removeMember: vi.fn(),
  },
}));

vi.mock("next/navigation", () => ({ useParams: () => ({ id: "org-1" }) }));
vi.mock("@/contexts/auth-context", () => ({ useAuth: () => mocks.auth }));
vi.mock("@/hooks/useOrganization", () => ({
  useOrganization: () => mocks.organization,
}));
vi.mock("@/services/service-factory", () => ({
  organizationService: {
    getOrganization: async () => ({ id: "org-1", owner_id: "user-1" }),
  },
}));

const { inviteMember } = mocks.organization;
const EMAIL = "ada@example.com";
const UNSENT = "Invitation saved, but the email was not sent";
const SENDING = "Sending the invitation again";
const SENT = `Invitation sent to ${EMAIL}`;

/** An answer the test gives when it chooses. */
function pendingAnswer() {
  let resolve!: (answer: { email_sent: boolean }) => void;
  let reject!: (err: Error) => void;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  inviteMember.mockReturnValueOnce(promise);
  return { resolve, reject };
}

function openPage() {
  return renderHook(() => useMembersPage()).result;
}

/** Leaves an unsent admin invite on screen, and returns its button. */
async function unsentAdminInvite(page: ReturnType<typeof openPage>) {
  inviteMember.mockResolvedValueOnce({ email_sent: false });
  await act(() => page.current.handleInvite(EMAIL, "admin"));
  return screen.findByRole("button", { name: "Send again" });
}

const rolesSent = () => inviteMember.mock.calls.map(([, , role]) => role);

describe("sending an unsent invitation again", () => {
  beforeEach(() => {
    inviteMember.mockReset();
    render(<Toaster />);
  });

  afterEach(async () => {
    act(() => {
      toast.dismiss();
    });
    await waitFor(() => expect(screen.queryByRole("listitem")).toBeNull());
    cleanup();
  });

  it("keeps keyboard focus on the button while it sends", async () => {
    const button = await unsentAdminInvite(openPage());
    const answer = pendingAnswer();
    button.focus();
    await userEvent.keyboard("{Enter}");

    const sending = await screen.findByRole("button", { name: "Sending…" });
    expect(document.activeElement).toBe(sending);
    await userEvent.keyboard("{Enter}");
    expect(inviteMember).toHaveBeenCalledTimes(2);

    await act(async () => answer.resolve({ email_sent: false }));
    expect(document.activeElement).toBe(
      await screen.findByRole("button", { name: "Send again" })
    );
  });

  it("ends the earlier invite as soon as a later one starts", async () => {
    const page = openPage();
    const button = await unsentAdminInvite(page);
    const later = pendingAnswer();
    let laterInvite!: Promise<void>;
    await act(async () => {
      laterInvite = page.current.handleInvite(EMAIL, "member");
    });
    await userEvent.click(button);
    await waitFor(() => expect(screen.queryByText(UNSENT)).toBeNull());
    await act(async () => {
      later.resolve({ email_sent: true });
      await laterInvite;
    });

    await screen.findByText(SENT);
    expect(rolesSent()).toEqual(["admin", "member"]);
  });

  it("sends a later invite only after the repeat was answered", async () => {
    const page = openPage();
    const button = await unsentAdminInvite(page);
    const repeat = pendingAnswer();
    await userEvent.click(button);
    inviteMember.mockResolvedValueOnce({ email_sent: false });
    let laterInvite!: Promise<void>;
    await act(async () => {
      laterInvite = page.current.handleInvite(EMAIL, "member");
    });
    expect(rolesSent()).toEqual(["admin", "admin"]);

    await act(async () => {
      repeat.resolve({ email_sent: true });
      await laterInvite;
    });
    expect(rolesSent()).toEqual(["admin", "admin", "member"]);
    // The later invite's own notice outlasts the closing of the earlier one.
    await waitFor(() => expect(screen.queryByText(SENDING)).toBeNull());
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(screen.getByText(UNSENT)).toBeInTheDocument();
  });

  it("offers the later role when the later invite failed", async () => {
    const page = openPage();
    await unsentAdminInvite(page);
    inviteMember.mockRejectedValueOnce(new Error("The request timed out"));
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    await act(async () => {
      await expect(page.current.handleInvite(EMAIL, "member")).rejects.toThrow(
        "The request timed out"
      );
    });
    logged.mockRestore();
    await screen.findByText(`Failed to send the invitation to ${EMAIL}`);
    await waitFor(() => expect(screen.queryByText(UNSENT)).toBeNull());

    inviteMember.mockResolvedValueOnce({ email_sent: true });
    await userEvent.click(screen.getByRole("button", { name: "Send again" }));
    await screen.findByText(SENT);
    expect(rolesSent()).toEqual(["admin", "member", "member"]);
  });

  it("keeps an unsent invite on record when the page was reopened", async () => {
    const page = openPage();
    const reopened = openPage();
    const first = pendingAnswer();
    let firstInvite!: Promise<void>;
    act(() => {
      firstInvite = page.current.handleInvite(EMAIL, "admin");
    });
    inviteMember.mockRejectedValueOnce(new Error("offline"));
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    let laterInvite!: Promise<unknown>;
    act(() => {
      laterInvite = reopened.current
        .handleInvite(EMAIL, "member")
        .catch((err: unknown) => err);
    });
    await act(async () => {
      first.resolve({ email_sent: false });
      await firstInvite;
      await laterInvite;
    });
    logged.mockRestore();
    await screen.findByRole("button", { name: "Send again" });
  });

  it("offers the newest role when two overlapping invites failed", async () => {
    const page = openPage();
    inviteMember.mockResolvedValueOnce({ email_sent: false });
    await act(() => page.current.handleInvite(EMAIL, "admin"));
    const second = pendingAnswer();
    const logged = vi.spyOn(console, "error").mockImplementation(() => {});
    let later!: Promise<unknown>;
    act(() => {
      later = page.current
        .handleInvite(EMAIL, "member")
        .catch((err: unknown) => err);
    });
    inviteMember.mockRejectedValueOnce(new Error("offline"));
    let newest!: Promise<unknown>;
    act(() => {
      newest = page.current
        .handleInvite(EMAIL, "viewer")
        .catch((err: unknown) => err);
    });
    await act(async () => {
      second.reject(new Error("offline"));
      await later;
      await newest;
    });
    logged.mockRestore();
    inviteMember.mockResolvedValueOnce({ email_sent: true });
    await screen.findByText(`Failed to send the invitation to ${EMAIL}`);
    await userEvent.click(
      await screen.findByRole("button", { name: "Send again" })
    );
    await waitFor(() =>
      expect(rolesSent()).toEqual(["admin", "member", "viewer", "viewer"])
    );
  });
});

// @vitest-environment jsdom

import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it } from "vitest";

afterEach(cleanup);

it("renders JSX and supports labelled form interaction in jsdom", async () => {
  const user = userEvent.setup();
  render(<label>Collection<textarea /></label>);
  const input = screen.getByRole("textbox", { name: "Collection" });
  await user.type(input, "2 Pikachu");
  expect((input as HTMLTextAreaElement).value).toBe("2 Pikachu");
});

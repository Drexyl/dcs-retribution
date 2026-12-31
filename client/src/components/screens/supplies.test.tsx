import SendSupplies from "./SendSupplies";
import SuppliesTable from "./SuppliesTable";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

const mockSend = jest.fn();
jest.mock("../../api/liberationApi", () => ({
  useSendSuppliesMutation: () => [mockSend],
}));

const supplies = {
  is_source: true,
  effects: ["Fuel limits how many aircraft can be sent."],
  items: [
    {
      id: "fuel",
      name: "Fuel",
      counted: false,
      stock: 99.6,
      planned: 40,
      target: 400,
      on_the_way: 25,
    },
    {
      id: "AIM-120C",
      name: "AIM-120C",
      counted: true,
      stock: 12,
      planned: 4,
      target: 20,
      on_the_way: 0,
    },
    {
      id: "GBU-12",
      name: "GBU-12",
      counted: true,
      stock: 0,
      planned: 0,
      target: 8,
      on_the_way: 0,
    },
  ],
};

test("shortages stand out", () => {
  render(<SuppliesTable supplies={supplies} />);
  expect(screen.getByText("100 t")).toHaveClass("warn");
  expect(screen.getByText("12")).not.toHaveClass("warn");
  expect(screen.getByText(/limits how many aircraft/)).toHaveClass("warn");
});

test("sends what was entered, and no more than planned flights leave", async () => {
  const edits = {
    busy: false,
    run: jest.fn((send: (revision: string) => unknown) => send("7")),
  };
  mockSend.mockReturnValue({ data: undefined });
  const onClose = jest.fn();
  render(
    <SendSupplies
      baseId="home"
      supplies={supplies}
      destinations={[{ id: "front", name: "Senaki" }]}
      edits={edits as any}
      onClose={onClose}
    />,
  );
  expect(screen.queryByText("GBU-12")).toBeNull();
  expect(screen.getByText("Send")).toBeDisabled();
  const enter = (label: string, value: string) => {
    const box = screen.getByLabelText(label);
    fireEvent.change(box, { target: { value } });
    fireEvent.blur(box);
  };
  enter("How much Fuel", "500");
  enter("How much AIM-120C", "3");
  fireEvent.click(screen.getByText("Send"));
  await waitFor(() => expect(onClose).toHaveBeenCalled());
  expect(mockSend).toHaveBeenCalledWith({
    cpId: "home",
    "if-match": "7",
    suppliesRequest: {
      destination_id: "front",
      fuel: 59,
      munitions: 0,
      weapons: { "AIM-120C": 3 },
      airlift: false,
    },
  });
});

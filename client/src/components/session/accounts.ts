import { AccountId } from "../../api/liberationApi";

export const ACCOUNT_NAMES: Record<AccountId, string> = {
  admin: "Global Admin",
  "blue-commander": "Blue Commander",
  "blue-general": "Blue General",
  "blue-officer": "Blue Officer",
  "red-commander": "Red Commander",
  "red-general": "Red General",
  "red-officer": "Red Officer",
};

export const ACCOUNT_IDS = Object.keys(ACCOUNT_NAMES) as AccountId[];

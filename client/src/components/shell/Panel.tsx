import { Icon, IconName } from "./icons";
import { ReactNode } from "react";

export default function Panel(props: {
  title: string;
  icon: IconName;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section
      className={`panel ${props.className ?? ""}`}
      aria-label={props.title}
    >
      <h2>
        <Icon name={props.icon} />
        {props.title}
      </h2>
      {props.children}
    </section>
  );
}

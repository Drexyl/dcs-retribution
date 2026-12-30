import { useGetAuditLogQuery } from "../../api/liberationApi";

export default function ActivitySection() {
  const { data } = useGetAuditLogQuery(
    { limit: 200 },
    { refetchOnMountOrArgChange: true }
  );
  if (data?.length === 0) {
    return (
      <section>
        <p>Nothing yet. Sign-ins and changes made on the web appear here.</p>
      </section>
    );
  }
  return (
    <section className="activity">
      <table>
        <thead>
          <tr>
            <th>Time</th>
            <th>Account</th>
            <th>Action</th>
            <th>Detail</th>
            <th>Address</th>
          </tr>
        </thead>
        <tbody>
          {data?.map((entry, idx) => (
            <tr key={idx} className={entry.ok ? undefined : "failed"}>
              <td>{new Date(entry.time).toLocaleString()}</td>
              <td>{entry.account}</td>
              <td>{entry.ok ? entry.action : `${entry.action} (refused)`}</td>
              <td>{entry.detail}</td>
              <td>{entry.address}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

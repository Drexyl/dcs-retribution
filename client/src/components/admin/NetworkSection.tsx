import { describeError } from "../../api/baseApi";
import {
  NetworkMode,
  NetworkStatus,
  useGetAcmeTermsQuery,
  useGetNetworkStatusQuery,
  useInstallCertificateMutation,
  useRequestCertificateMutation,
  useSetNetworkModeMutation,
} from "../../api/liberationApi";
import { FormEvent, useState } from "react";

const MODES: Record<NetworkMode, { title: string; detail: string }> = {
  local: { title: "This PC only", detail: "Nobody else can connect." },
  lan: {
    title: "Local network",
    detail:
      "Anyone on your home network can sign in. The connection isn't encrypted.",
  },
  internet: {
    title: "Internet",
    detail:
      "Anyone can reach the sign-in page. Encrypted with HTTPS. Forward the port below on your router.",
  },
};

function ModeForm(props: { status: NetworkStatus; refetch: () => void }) {
  const { status, refetch } = props;
  const [mode, setMode] = useState(status.mode);
  const [domain, setDomain] = useState(status.domain ?? "");
  const [lanPort, setLanPort] = useState(status.lan_port);
  const [internetPort, setInternetPort] = useState(status.internet_port);
  const [setNetworkMode, { error, isLoading }] = useSetNetworkModeMutation();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    await setNetworkMode({
      networkConfigJs: {
        mode,
        lan_port: lanPort,
        internet_port: internetPort,
        domain: domain.trim() || null,
      },
    });
    refetch();
  };

  return (
    <form onSubmit={submit}>
      <h2>Who can connect</h2>
      {(Object.keys(MODES) as NetworkMode[]).map((id) => (
        <label key={id} className="mode">
          <input
            type="radio"
            name="mode"
            checked={mode === id}
            onChange={() => setMode(id)}
          />
          <span>
            <strong>{MODES[id].title}</strong>
            <span>{MODES[id].detail}</span>
          </span>
        </label>
      ))}
      {mode === "lan" && (
        <label>
          Port
          <input
            type="number"
            min={1}
            max={65535}
            value={lanPort}
            onChange={(e) => setLanPort(e.target.valueAsNumber || 0)}
          />
        </label>
      )}
      {mode === "internet" && (
        <>
          <label>
            Domain name
            <input
              value={domain}
              placeholder="dcs.example.com"
              onChange={(e) => setDomain(e.target.value)}
            />
          </label>
          <label>
            Port
            <input
              type="number"
              min={1}
              max={65535}
              value={internetPort}
              onChange={(e) => setInternetPort(e.target.valueAsNumber || 0)}
            />
          </label>
        </>
      )}
      <button className="primary" disabled={isLoading || status.changing}>
        Apply
      </button>
      {error && <p role="alert">{describeError(error)}</p>}
      {status.error && <p role="alert">{status.error}</p>}
      <p role="status">
        {status.changing
          ? "Applying…"
          : `Now: ${MODES[status.active].title}. Address: ${
              status.urls.join(" or ") || "unknown"
            }`}
      </p>
    </form>
  );
}

function LetsEncryptForm(props: { status: NetworkStatus; refetch: () => void }) {
  const { status, refetch } = props;
  const [domain, setDomain] = useState(status.domain ?? "");
  const [staging, setStaging] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [showTerms, setShowTerms] = useState(false);
  const terms = useGetAcmeTermsQuery({ staging }, { skip: !showTerms });
  const [request, { error }] = useRequestCertificateMutation();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    await request({
      certificateRequestJs: { domain, staging, accept_terms: accepted },
    });
    refetch();
  };

  return (
    <form onSubmit={submit}>
      <h3>Free certificate from Let's Encrypt</h3>
      <p>
        Point your domain at this connection and forward port 80 to this PC
        first. It then renews by itself, so keep port 80 forwarded.
      </p>
      <label>
        Domain name
        <input
          required
          value={domain}
          placeholder="dcs.example.com"
          onChange={(e) => setDomain(e.target.value)}
        />
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={staging}
          onChange={(e) => {
            setStaging(e.target.checked);
            setAccepted(false);
          }}
        />
        Test run. Browsers will warn about the certificate.
      </label>
      {!showTerms && (
        <button type="button" onClick={() => setShowTerms(true)}>
          Get the terms of service
        </button>
      )}
      {terms.isError && <p role="alert">{describeError(terms.error)}</p>}
      {terms.data && (
        <label className="check">
          <input
            type="checkbox"
            checked={accepted}
            onChange={(e) => setAccepted(e.target.checked)}
          />
          <span>
            I accept Let's Encrypt's terms of service:{" "}
            <span className="address">{terms.data.url}</span>
          </span>
        </label>
      )}
      <button
        className="primary"
        disabled={!accepted || status.certificate_requesting}
      >
        {status.certificate_requesting ? "Requesting…" : "Get certificate"}
      </button>
      {error && <p role="alert">{describeError(error)}</p>}
      {status.certificate_error && (
        <p role="alert">{status.certificate_error}</p>
      )}
    </form>
  );
}

function OwnCertificateForm(props: { refetch: () => void }) {
  const [certificate, setCertificate] = useState<File | null>(null);
  const [key, setKey] = useState<File | null>(null);
  const [install, { error, isSuccess }] = useInstallCertificateMutation();

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (certificate === null || key === null) {
      return;
    }
    await install({
      ownCertificateJs: {
        certificate_pem: await certificate.text(),
        private_key_pem: await key.text(),
      },
    });
    props.refetch();
  };

  return (
    <form onSubmit={submit}>
      <h3>Your own certificate</h3>
      <label>
        Certificate and chain (PEM)
        <input
          type="file"
          onChange={(e) => setCertificate(e.target.files?.[0] ?? null)}
        />
      </label>
      <label>
        Private key (PEM, no password)
        <input
          type="file"
          onChange={(e) => setKey(e.target.files?.[0] ?? null)}
        />
      </label>
      <button disabled={certificate === null || key === null}>Install</button>
      {error && <p role="alert">{describeError(error)}</p>}
      {isSuccess && <p role="status">Certificate installed.</p>}
    </form>
  );
}

function CertificateSummary(props: { status: NetworkStatus }) {
  const certificate = props.status.certificate;
  if (certificate === null) {
    return <p>No certificate yet. Internet access needs one.</p>;
  }
  const date = new Date(certificate.expires).toLocaleDateString();
  return (
    <p>
      {certificate.domains.join(", ")}, issued by {certificate.issuer}.{" "}
      {certificate.expired ? `Expired ${date}.` : `Expires ${date}.`}{" "}
      {certificate.automatic
        ? "Renews automatically."
        : "Install a new one yourself before then."}{" "}
      {certificate.staging && "This is a test certificate."}
    </p>
  );
}

export default function NetworkSection() {
  const [busy, setBusy] = useState(false);
  const { data, refetch } = useGetNetworkStatusQuery(undefined, {
    refetchOnMountOrArgChange: true,
    pollingInterval: busy ? 1000 : 0,
  });
  if (data === undefined) {
    return <section aria-busy="true" />;
  }
  const nowBusy = data.changing || data.certificate_requesting;
  if (nowBusy !== busy) {
    setBusy(nowBusy);
  }
  return (
    <section>
      <ModeForm status={data} refetch={refetch} />
      <h2>HTTPS certificate</h2>
      <CertificateSummary status={data} />
      <LetsEncryptForm status={data} refetch={refetch} />
      <OwnCertificateForm refetch={refetch} />
    </section>
  );
}

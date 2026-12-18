import { Reveal } from '../components/Craft';

const STACK = [
  ['AWS Amplify', 'hosts this site'],
  ['Amazon Cognito', 'usernames and logins for all three desks'],
  ['API Gateway', 'checks every login before a request gets in'],
  ['AWS Lambda ×4', 'one small function per desk, each with its own permissions'],
  ['Amazon DynamoDB', 'shelves, requests, deliveries and each person\'s updates'],
  ['Amazon S3', 'private photo and video proof, deleted after 30 days'],
  ['Amazon Bedrock', 'reads Hinglish: how many, what and where'],
];

export default function About() {
  return (
    <div className="wrap page">
      <p className="hand page-hand">the notice on the side of the board</p>
      <h1>About Sardi Saathi</h1>
      <div className="paper about-note">
        <p>
          Sardi Saathi is a winter relief board for Jaipur. A neighbour who sees someone cold or hungry pins the need,
          with a photo or video as proof. A coordinator checks the proof, the nearest verified volunteer with the right
          stock is matched by PIN code, and the item is delivered. Nothing can be promised twice.
        </p>
        <p className="muted">Made for Winter Hacks 2026. We never ask for names or faces of the people who are helped.</p>
        <p className="muted small">Tonight's temperature and air quality come live from <a href="https://open-meteo.com/" target="_blank" rel="noreferrer">Open-Meteo</a> (free, CC BY 4.0).
          “See on map” links open <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>. The Santa figures, icons and board design are drawn for this project.</p>
      </div>
      <Reveal>
        <div className="packing-slip">
          <div><h3>Packed with</h3><p className="muted">All serverless on AWS. It costs nothing while nobody is using it.</p></div>
          <ul>
            {STACK.map(([a, b]) => (
              <li key={a}><b>{a}</b><span>{b}</span></li>
            ))}
          </ul>
        </div>
      </Reveal>
    </div>
  );
}

import { Link } from 'react-router';
import { useLinkTo } from '../app/state';

export function NotFound() {
  const linkTo = useLinkTo();
  return (
    <main className="main">
      <div className="h1wrap">
        <h1 className="h1">Няма такава страница</h1>
        <p className="h1sub">
          <Link className="lnk" to={linkTo('/')}>
            Към картата
          </Link>
        </p>
      </div>
    </main>
  );
}

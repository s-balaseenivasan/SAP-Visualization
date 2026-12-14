import {
  TransactionResultsPage,
  ATTACHMENT_STATES_HIDDEN,
  type TransactionResultsPageProps,
} from '../components/results/TransactionResultsPage';

export { ATTACHMENT_STATES_HIDDEN };

export function Results(props: TransactionResultsPageProps): React.JSX.Element {
  return <TransactionResultsPage {...props} />;
}

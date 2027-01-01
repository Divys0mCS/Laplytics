"""Offline final holdout benchmark, isolated from development selection."""
from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from app.live.staging.archive_fetch import REPO, PRIVATE
from app.live.staging.experiment_features import prepare_experiment, validate_dataset, FEATURE_NAMES_V2
from app.live.staging.experiment_models import select_candidate, fit_predict, metrics, disjoint, CANDIDATES
from app.live.staging.experiment_scope import SessionScope, PREVIOUSLY_REVIEWED_CIRCUITS
from app.live.staging.research_features import ResearchAuthority
from app.live.staging.research_fixture import fictional_chunk, FIXTURE_ENV


def reserve_holdout(ledger, test):
    """Local one-attempt guard; no claim of independent proof of novelty.

    Reserve individual circuit/session/meeting IDs before prediction, even if
    the subsequent process fails. Do not delete reservations to retry a test.
    """
    root = Path(ledger).resolve()
    if root.is_relative_to(REPO) and not root.is_relative_to(PRIVATE):
        raise ValueError("Holdout ledger must be kept outside tracked repository files")
    root.mkdir(mode=0o700,parents=True,exist_ok=True)
    paths = []
    for field in ("circuit_key","meeting_key","session_key"):
        for value in sorted({getattr(row,field) for row in test}):
            key = sha256(f"phase16-holdout-v1:{field}:{value}".encode()).hexdigest()
            paths.append(root/key)
    if any(path.exists() for path in paths):
        raise ValueError("Holdout already reserved; obtain new unseen circuits")
    for path in paths:
        try:
            fd = os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:
            raise ValueError("Holdout already reserved; do not retry") from None
        os.close(fd)


def run_experiment(dataset, *, authority, confirm_untouched=False, ledger=None):
    authority.require()
    if dataset.fictional_self_test != authority.fictional_self_test:
        raise ValueError("Experiment authorization classification mismatch")
    if not authority.fictional_self_test and (confirm_untouched is not True or ledger is None):
        raise ValueError("Explicit untouched test declaration and private attempt ledger required")
    counts = validate_dataset(dataset)
    train,development,test = (dataset.partition(role) for role in ("train","development","test"))
    disjoint(train+development,test,left_roles={"train","development"},right_role="test")
    if {row.circuit_key for row in test}&PREVIOUSLY_REVIEWED_CIRCUITS:
        raise ValueError("Previously reviewed test circuit")
    selection = select_candidate(train,development,authority=authority)
    result = {"classification":"fictional_experiment_only" if authority.fictional_self_test else "private_authorized_offline_experiment",
              "scope_fingerprint":dataset.scope_fingerprint,"label_counts":counts,"feature_names":list(FEATURE_NAMES_V2),
              "training_and_development_candidates":list(selection.candidates),"selected_candidate":selection.selected_candidate,
              "test_evaluated":False,"test":None,"rights_independently_verified":False,
              "test_novelty_independently_verified":False,"original_receipts_verified":False,
              "model_weights_saved":False,"real_ml_enabled":False,"production_live_enabled":False}
    if selection.selected_candidate is None:
        return result | {"assessment":"no_development_candidate"}
    if selection.selected_candidate not in CANDIDATES:
        raise ValueError("Unregistered selected model")
    if not authority.fictional_self_test:
        reserve_holdout(ledger,test)
    # Selection is fixed before refitting on train+development. Only one model
    # reaches the test set, with no later parameter choice based on test results.
    predictions = fit_predict(selection.selected_candidate,train+development,test)
    report = metrics(test,predictions)
    return result | {"test_evaluated":True,"test":report,
                     "assessment":"fictional_only" if authority.fictional_self_test else (
                         "offline_candidate_improved" if report["majority_and_improvement_gate"] else "test_baseline_not_beaten")}


def fictional_experiment():
    authority = ResearchAuthority(fictional_self_test=True)
    with TemporaryDirectory(prefix="laplytics-phase16-") as temp:
        scopes = []
        for i, role in enumerate(("train","train","development","development","test","test")):
            chunks = tuple(fictional_chunk(Path(temp)/f"session-{i}-{j}",index=i,duration=120,
                                          offset=60*j,seconds=60).directory for j in range(2))
            scopes.append(SessionScope(role,900+i,chunks))
        dataset,scope = prepare_experiment(scopes,authority=authority,confirm_private_authorization=True,env=FIXTURE_ENV)
        result = run_experiment(dataset,authority=authority)
        return result | {"selected_manifest_sessions":len(scope["sessions"]),"observations":scope["observations"],
                         "self_test_passed":result["test_evaluated"] and result["assessment"]=="fictional_only"
                            and not result["real_ml_enabled"]}

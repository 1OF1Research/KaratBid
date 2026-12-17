#!/usr/bin/env python3
"""Preserve and offline-verify the three 2026-12-16 KaratBid testnet journeys.

  python3 scripts/verify-journey.py                  # all three runs, offline
  python3 scripts/verify-journey.py --run client     # one named run
  python3 scripts/verify-journey.py --self-test      # mutation regressions
  python3 scripts/verify-journey.py --live           # plus read-only re-check
  python3 scripts/verify-journey.py --strict-live    # fail on any gap in it
  python3 scripts/verify-journey.py --collect client # read-only collection
                                                     # to a new file only

Runs are "original", "client" and "client-safety" (run 3, the shipped
safety client). Run 3's manifest holds its 27 journey transactions
only: the later keeper pass (11 lifetime extensions and a mock re-seed
of the same dated reading, evidence/2026-12-16/keeper-pass.json) is
not in it and is verified separately by scripts/verify-keeper.py,
and the state reads and lifetimes
in that manifest are as of collection, after that keeper pass, so
they are not the journey's own closing lifetimes.

Offline work is Python standard library only. Each run is a named,
immutable descriptor below: exact network, accounts, contracts, WASM
digests and sizes, and the exact label/hash/ledger rows. A saved file's
SHA-256 is pinned here, outside the file; a digest identifies a copy and
cannot by itself certify a network, so the contents are also checked.

What the offline check really does, per run:

* Saved record: strict JSON (duplicate keys refused, in saved files
  and in network replies alike), exact key and row sets and order,
  unique hashes, canonical base64, floats refused and booleans allowed
  only in their named fields, so no boolean can stand in for an
  integer, and capture chronology: a collection time or ledger before
  the work it read is refused. Summary-only fields, where a run has a
  source summary, are bound to that pinned file re-read whole; a run
  without one may not invent the section.
* Signed intent: every transaction envelope is decoded with a strict
  XDR reader for the operation shapes these journeys use (create
  account, change trust, invoke host function, with preconditions,
  memos, Soroban resources, footprints and authorisation trees);
  unknown shapes, bad padding and trailing bytes are refused. The
  network transaction hash is recomputed as SHA-256 of the network id,
  the transaction envelope type and the transaction bytes, and a source
  Ed25519 signature is verified in pure Python. Address-credential
  authorisation signatures are verified over their Soroban
  authorisation preimage. Uploaded WASM bytes are hashed, deployed
  contract ids are re-derived from their preimages, and the price, lot,
  both offers with all three deductions, acceptance, settlement,
  withdrawal and upgrade proposal are read from the signed arguments,
  so the reference and both nets are derived, never trusted from a
  summary field.
* Observed outcomes: every result XDR is decoded strictly (success
  code, one inner operation of the envelope's type, fee charged equal
  to the Horizon fee row), every ledger header is decoded whole
  (protocol, sequence, whole-second and millisecond close, previous
  header hash where the captured ledgers are adjacent), transaction
  and contract events are decoded and must appear byte for byte inside
  the saved result metadata, the unique settlement transfer event must
  match its transaction, ledger, token, sender, receiver, asset,
  W id and amount together, the RPC event id, every effect id and
  paging token are derived from the ledger and the transaction's named
  position in it, and effects, contract reads, balances, nonce, empty
  pending upgrade and storage lifetimes are reconciled with the signed
  intent, each modification ledger inside the window that run's own
  transactions allow.
* Live re-check: only with --live or --strict-live, and printed as its
  own line, coverage by field. Expired history (older than the oldest
  ledger the RPC retains), a missing field inside retained history and
  a mismatch are kept apart; a mismatch always fails, and strict mode
  fails unless every advertised field was compared. Offline runs say
  plainly that no live check was made and stay fully usable.

Truthful limits. The result metadata (TransactionMeta v4) is not
decoded field by field: its version is checked and every saved event
must be present in it byte for byte, which binds the events to the
metadata without claiming a full metadata schema. The ML-DSA-44 upgrade
signature is not re-verified here, because the standard library has no
ML-DSA; its length, the proposed WASM hash, the public key in the
signed init and the final nonce and empty pending state are checked,
and the network's acceptance of the proposal stays an observed outcome,
not an offline cryptographic proof. No optional pinned ML-DSA check
ships here: the standard library has none and the system OpenSSL this
was measured on (3.0.13) has no ML-DSA either, so one would mean a new
dependency in the offline judge route; an independent review verified
the three signatures with OpenSSL 3.5.10, and that stays its record,
not this script's claim. Captured records cannot certify
network inclusion, current availability, account ownership or the
provenance of the labelled mock's seed; --live compares envelopes,
results and events byte for byte with public testnet reads while history
is retained, and checks live metadata by version, length and embedded
events only, because its resource counters were measured moving between
RPC reads of the same transaction (2026-12-16). No keys are
read and no write is ever sent: collection is public Horizon/RPC reads
plus unsigned simulated contract reads, staged and validated before it
is preserved, and it refuses to overwrite an existing file.
"""
import argparse, base64, copy, hashlib, json, os, struct, subprocess, sys, time
import urllib.error, urllib.request
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PASSPHRASE = "Test SDF Network ; September 2015"
RPC = "https://soroban-testnet.stellar.org"
HORIZON = "https://horizon-testnet.stellar.org"
USER_AGENT = "karatbid-verify-journey/2"
REFERENCE_TOKEN = "CC2RBGYNCFBCVENIDL5BFBWPH4OUZM2UA3OD2K2N54GLMWCC4KWPVAGO"
WASM = {
    "karatbid": "9351e4b05307d1d57e187a0fed8cfa3df00c9fe88870f0df662993a07044462a",
    "labelled_mock": "272b115c110f70abfed70b1f2b994b8386dd89f27663b04c56dfcfa259e8a65f",
    "payout_account": "4944d0e6b39a97d6ddbbbfc4484026509e8d6688b55ff117b319d015c6a28fd5",
}
WASM_SIZES = {"karatbid": 28488, "labelled_mock": 3533, "payout_account": 1712}

RUNS = {
    "original": {
        "price_raw": 367_369_500_000, "price_ts": 1_797_451_430,
        "file": "evidence/2026-12-16/manifest.json",
        "sha256": "9564836a5b085464335877a16b516b138e7ebbc65d4a370d3872427bec520d15",
        "contracts": {'karatbid': 'CB2UDVFQBCGRDZFCM2MRYEGOHLRGEYQYRD6BVBON46X4MLIFUYR2AB2U', 'labelled_mock': 'CDTF3I5MR4OJ2G5NS3SNNP245BQ2GAA3R3T34HH6B7L2A2WWPEO7DGBQ', 'payout_account': 'CBQQZ6VZZTMEXMFKZR2YUYBJRZ6I275455YTAMZPWDYZW462JODZMGOP', 'testdollar': 'CBETAZYU7KZNN5IPOYSL3XUSVRZJBWUG2MMFQT7OEV6ZJLUHQF7NQBBY'},
        "accounts": {'admin': 'GCRCDY6IN6M2KFCBSQ5ZKWHN3HEPB4O32XXAX27RGETXP3QAYVEFMK26', 'seller': 'GC3MEKNPCSB5LGAUTIE4WHCGWYTFBFDJCHE5WJE5VQEPUYDFQFTTQ4QP', 'refiner_a': 'GDYURIZVM5F3XL4DPQIWDUBXOFII4QIDY3NOXUCFXA4SU5AGFYGSR55Z', 'refiner_b': 'GCIC57YRDWHIQ5MELU2LMPMETYIVXED6JXFPKL32SE22UNPAY65KPLYU'},
        "rows": [['friendbot-admin', '65e8fe3cb3c549e31e78265a4cf4ace4f3f194b5d0e47f5b3cf11abc3eb52dbd', '6286228'], ['friendbot-seller', '98c909a8cd3befac47cbaab756acdff5b4ef118c317f6b53cf93b333e138a464', '6286229'], ['friendbot-refiner-a', 'de779dc3760130875eabe1d7bf1aa42721779bb6e18a53e946dc9843d90d7619', '6286230'], ['friendbot-refiner-b', '7e35a91858f510152499ea9ea9fec88e283b8b49c36293376cb8b6f06064e5b9', '6286231'], ['mock-wasm-upload', 'fbaec40ddd9b68a7dec9bd42848290699a758b6deb2dd18bc7d1ba6e7e8134b7', '6286235'], ['mock-deploy', '8db1e71b3e8a0a5b3239563102cb3e7a2d94046836ae211e8243a37ffe560369', '6286236'], ['testdollar-sac-deploy', 'fb40947e8e4a2d74ff545bbecdc86d1f94da7ed6fe660490ed8b307d9089ae99', '6286239'], ['payout-wasm-upload', 'ac81451b38588955a2d04e43d9a28c73e95ab45f390320cc2f8175db2e4bfffd', '6286241'], ['payout-deploy', 'e335cbad151340d4eeb97e25cf5b0ef9a15f8c408f49085e7a4e837fef628c1d', '6286242'], ['karatbid-wasm-upload', 'ce569bc835b547edebaad523d76e10801a05bb7f7167eb57bebe742c55f1ff01', '6286243'], ['karatbid-deploy', '44b1de9d150da496f7c581ca1a10bc8557db9d4b617c835eb159bde391b62204', '6286244'], ['mock-init', 'e9a39df4012c1c66ee37a616020c5de470dd8e7cf19e84a13bfee2f977e91506', '6286248'], ['mock-set-price', 'e9320aaedd6d22c576e8cded0808290b39a063833426e695e2d1fdf00fcc269d', '6286249'], ['payout-init', 'c90860526f6ba453fd7b345414e8f0ca3f6456be577f2b2c284bd18021ac2b2a', '6286250'], ['karatbid-init', '9664ce9058df7d6c059d8666b9b27810d6628231617b88aac288f44c336df98b', '6286252'], ['trust-seller', 'e9f6654facb1549382b40b3c89ed8c423e44fab225fc88b9e009d81681de917f', '6286255'], ['trust-refiner-a', 'a897ed81d614f60e1fb33fc8fe8269cb0a6d5b6b95c706e4b2b11a3167f5d060', '6286256'], ['trust-refiner-b', '457b9af0f91cccd754753a4e261f44f147074a6beeb0f460ad110067189ba943', '6286257'], ['create-lot-w', '67e20650bf56f74bf3019e666ef518c33ff16d8bf1b23e289255a79e0d1986b2', '6286260'], ['offer-a', '31ef3a9d46a8a52bc32bfb5ce76c29fdcb9b44ebea93e59833c1674a2958cc9a', '6286264'], ['offer-b', '3a2570a2e507616a00a48c38843174028f1acb91d498808bd5a349724971c2c0', '6286266'], ['mint-testdollar-b', '5292bd00816ca0712bc4476d58204a8b73a3666d378fb86f9576138415fc9d21', '6286269'], ['accept', 'e9baadfaaf5acf96ee42efde0ccc4c2866abd8616fa6dceaa2495ab7a5c84ced', '6286270'], ['settle', 'f646b05883c4cdd63322e0c65eb7f27e23ae83d59dd85cad70202f7d0e40e096', '6286291'], ['withdraw', 'a1e5f255b7cb4de457ce52bc7d6233c010a054fdeee30126e848417e6e84e56f', '6286296'], ['propose-upgrade-ml-dsa', 'fc0b0237973261394206c45b6d9bef210d1f76c6e1f06267ab381a489d6793c8', '6286300'], ['cancel-upgrade', 'fef0f15abc3aa9e6c90a113d512f5c6e86bbe662ec408728c711bfe91be39c37', '6286302']],
    },
    "client": {
        "price_raw": 367_369_500_000, "price_ts": 1_797_451_430,
        "file": "evidence/2026-12-16/client-manifest.json",
        "sha256": "08657d3e3053694e0994cb5f4960a77a2fdd5ad84571ddd2103f3f593c7ac527",
        "summary_file": "evidence/2026-12-16/client-journey.json",
        "summary_sha256": "c3374678d3cc4f542ff9fc61ad596f9efed647de02fdb59fa33982859ce614f4",
        "contracts": {
            "karatbid": "CAQ3BIKZ5QO4O5MRCO4XW5ME56T2T6G4WEMY7SYOYA2P5RWIAORJHCAA",
            "labelled_mock": "CCUIXL2DVPZBDKNIKO2GDVJYPAP6ZSIYHQ6IKAXK2T23YXA56YP6UVSM",
            "payout_account": "CAC6ULJZLCIFKVEWJC4GXPODFVYWJ6KTR5BRXELZ2NLGLBZXYT2563PM",
            "testdollar": "CCZWUEKRU5SYO5F4PRNS645QAU2F7YT2MALZFGYLF75F37E6U4ZOMXPO",
        },
        "accounts": {
            "admin": "GB576BJT6HDKBIPU67LGLO53MHSBMG5ACQ57SVAKTQBYM2OQX3HAJKUX",
            "seller": "GAH77OETJIF2BO5C4ACM6ZVPQCUC54EITZKCYBYAXPQIEIGV6OSDYSHK",
            "refiner_a": "GC6QLQJJ5U7GO55HKECZ22DPT6Y2PO775CCL5TGP6DUZNZVBQAN6X4YL",
            "refiner_b": "GCRJQL3KVKWFPUKDWDXMYHC53RSRD7OO47J3Q5JRS2YVU4WQLFSP3B3T",
        },
        "rows": [['friendbot-admin', '1408b63b8de79ba640f40f628c19ec85d6e9c4708f79a8829507cd430db8303f', '6287327'], ['friendbot-seller', 'cca47c325bf467882f25eb22b91ffa45a88d307cf81d00b59886cc26512ff8ce', '6287328'], ['friendbot-refiner_a', '21aa79780679e3c2bbc27a6d9040385b70a110118c71389e47b200cabbad639d', '6287329'], ['friendbot-refiner_b', '38a6a77206d24307d52cfc28b14fb0ee7c1528e7fe2b418075c9c554a27a8d7b', '6287330'], ['testdollar-sac-deploy', 'c8a059d64af070b79692d9bc8c7acd3ba2d88d76d84a0ec4364d9dcdeaa45cf8', '6287331'], ['mock-wasm-upload', '670c120a33c00173931a01687fa45da2c45f376d8b886d7702d44e4ac87ad305', '6287332'], ['mock-deploy', '450cd8bbf931e5f8cef688750fa539b73764d597ba9698d76b621468b7db224e', '6287333'], ['payout-wasm-upload', 'f626de4b8ed803c3a7ee55cce425e7a85d7bb65ab9afc8343d032130a7ec0a86', '6287334'], ['payout-deploy', '7b022a6cba41e9897c39d1508c144a8121632d728689e4994b5b7f788ee9ec5d', '6287335'], ['karatbid-wasm-upload', 'c2d1aa11531e80ffa88e6efae079925a05e8de9515502c6dd45444886275403b', '6287336'], ['karatbid-deploy', 'dcd22801cc67c010137ef72dcfbb06d297f638ce6101d009e1d91ca8698136e4', '6287337'], ['mock-init', '380dfaa09d62e136fe60c67983282be8700c5493c91667391592b791d3dffe45', '6287338'], ['payout-init', '9de46e5103076892a80ccf52adad188e0b29f6d8f28e002f16fdfe9fdc63b069', '6287339'], ['karatbid-init', '8081b953bd568b7478d4e68ad1c10ff3959e77720787ebd71427b3086e6f63c8', '6287340'], ['mock-set-price', '5bfa8af2399405f7724ce95dfd5a5314728894766df3bf560eb2d5eee1e34d61', '6287341'], ['trust-seller', '84b22c753bf167c70779b3a326a3bb240351ed42e01c5b1492519cd5d290143e', '6287342'], ['trust-refiner_a', 'd9ef4a15203a509894a18938e946dc5784b1f2bdebd7f138b70da37ce4adb379', '6287343'], ['trust-refiner_b', '7b63a009c5a4e3875fa458eb65ebe8cdc1cecf8c68bb38cec3f44b0cba7d52a5', '6287344'], ['create-lot-w', 'f7b3a7ba5a2cbd825434e02a6730ed8f0eb35e2cf5e186a2976313ca2c90de4c', '6287345'], ['offer-a', '3de565ec0b04628fb075a735dabbb9f25756f630b065c7a73fe34c754d5a30b5', '6287346'], ['offer-b', '6f5730905b3532fe853fbcec7d9733cc3b2dea20b388afa0977265b423d43e0a', '6287347'], ['mint-testdollar-b', '219dab807f98f95cdd501770dc7e40293b453f4a5bab0d11d41d7032c823d5b9', '6287348'], ['accept', '3a1e4bbc4459c09ef2fb35e6cecb1d046214908adfc689e91d44841253d7499f', '6287349'], ['settle', 'a39befd28090682fcc89eb1b26ecb640956716fe6262651fe92a2b0f842ea48a', '6287350'], ['withdraw', 'f934eb1ecb5f59759a3e944809a8562b1ab8df936e7aa6050affac783d668b35', '6287351'], ['propose-upgrade-ml-dsa', '1d54a8d6fc4fd642cb5685bd629d94c82c5900c339213e71d548fec4d5b8195d', '6287353'], ['cancel-upgrade', '0a3a9e1f5d521563e9a1bd141ff1819556fcb44b0d803c32a2a355696488081a', '6287354']],
    },
    "client-safety": {
        "price_raw": 370_129_300_000, "price_ts": 1_797_463_480,
        "file": "evidence/2026-12-16/client-safety-manifest.json",
        "sha256": "928686d46a0ef06b532994c9c82dd389d9e102dc413d867a30a8f06e46a8d91b",
        "summary_file": "evidence/2026-12-16/client-safety-journey.json",
        "summary_sha256": "f59e05d8edcf922f0dad2ff12eaeb8075e5bb6372b71523c3a6011a181a6992d",
        "collection_note": " This run was collected after its keeper pass "
                           "(evidence/2026-12-16/keeper-pass.json: 11 lifetime "
                           "extensions and a mock re-seed of the same dated "
                           "reading); those keeper transactions are not in "
                           "this manifest, and the reads and lifetimes here "
                           "are as of collection, after that pass, not the "
                           "journey's own closing lifetimes.",
        "contracts": {'karatbid': 'CDZZFTUBIEQAOATSHEA3576RNFWYIHM5F5U756JVFQWRFJIOUY6PXSPW', 'labelled_mock': 'CCLUWDJCANHZOQ6NIL4VNBOAVZBQW3ES2NW6EQVSGHJBSG4Z4EOWHKZR', 'payout_account': 'CDZGYQTQJZPQSPFYMEZIECJSJRXUFMRSJB7M2DZCJFXIVUTWM62W3K6H', 'testdollar': 'CCPUNXQM26RJGVR2CTX5WUSIYHB53OL3YB2Q56VW2UNSAYPRM65343KH'},
        "accounts": {'admin': 'GBAFMRUX4OCMIRDFI4KD6OJMEDA7ZANZGESOLMVEUVYOROKC2WEXBD7V', 'seller': 'GDNJU2DLQRNVZKENKP57ICQADJL6GB4UMXNER2P3X5ZEVXTFBAVGIME4', 'refiner_a': 'GDL3MDIX7YHONBTNDTG7NZXEUKWTEGROADMAHYU6ME7RC4LJ64MP2HKT', 'refiner_b': 'GALHFH3SFM3JCIO5KCKIKCS5KMF5DFBAF5Y7P2XI2MTZRBRPE2UIJNRB'},
        "rows": [['friendbot-admin', '2bcf8604a97cf44977c5bc0509040206a2766b7fbc55ba7da3774783ca10075c', '6288031'], ['friendbot-seller', '62643aef72435511f1adaebbc40976eee6212a100e98035462cdfca77d19def2', '6288033'], ['friendbot-refiner_a', '0389c7f1c30e43e65500f92b3f14eca031b532b0c513e2edcc05ac565c97f20d', '6288034'], ['friendbot-refiner_b', 'd2d71548e345396ca3257585ef98f55ec7f1b518b3bd29bf529f166efea19a76', '6288035'], ['testdollar-sac-deploy', 'a925f65df7de73242a9b07ffdee2897687bb94f1b2d9fb869187b98349cb634d', '6288036'], ['mock-wasm-upload', 'aa195d207bf416f555a6d85ed282ca461970601de26c192cee086e58b8a5bb20', '6288037'], ['mock-deploy', '8f4775d6723d3d0b851564375754f13d04a840fc763ff483af298ad71cfff0ad', '6288038'], ['mock-init', '636af99d294828d37c5da2dc43850cca99821f7fdd27e8e8ed77e38c2a5bc677', '6288041'], ['payout-wasm-upload', '53f4982ea77472a6879039da6afa0ca60ae30ed8400ec4c0083f0f59b0d7e369', '6288042'], ['payout-deploy', 'f7f81331cbfa822eef892f316045373b4726dda10d8c6ffb3582721b4739cd6d', '6288043'], ['payout-init', '06eb2f99d154de5b3898a2084ba658d6788d7cd536aa31e65e48ddbcb6f6a847', '6288044'], ['karatbid-wasm-upload', '5331dcd8af15ab096ecd1d7e346999e0eb8b969e7ce359ecad0ef2b82c863054', '6288045'], ['karatbid-deploy', 'd0964d10e85543684030a7b9e2166996d03f4dbdb3b74e8630aad7246a96cf5e', '6288046'], ['karatbid-init', '1d3eb27a756434ba0ae6f0d4269cbfde671ea1eae100b363e95677ce8a865b14', '6288047'], ['mock-set-price', 'a97707463b5ffbf484afb4d41f401a7bb7de1c22869faf44d11230e6890114df', '6288048'], ['trust-seller', '61cda853f594dea9432b1713fd4d66d330cd25136ed707be535db23268dc3efa', '6288049'], ['trust-refiner_a', '564105f65b6d7795777aca830d2f69efc62fe7e57da138bb3d5a6dd2d8e8b88e', '6288050'], ['trust-refiner_b', '67c7e338b2abb15bb5417109fdb7394327e5e2f3bd29def9a8ad4c6f40def0b3', '6288051'], ['create-lot-w', '5ffd9be9a15f0d0e9ff8309d1f3023186836511338ca0c48833707304c8759c3', '6288052'], ['offer-a', 'c4ab4450742cab5f9c70ee9ee699c3fa4d98e4e0aa7d9b1423dbe8da80526a5d', '6288053'], ['offer-b', '73da06ebd719c44e24a5de31e3392deab89de9c6adfc3ebd15f02e9b6f9b5747', '6288054'], ['mint-testdollar-b', '352891b8e88d838a0c79e9167cb070d77d38a96045b3fbb7c3f0853b11330fca', '6288055'], ['accept', 'dc1ae86af90e9defb5c80dec0c18107241d2b29c2ecad6cbcf42918fda62f1e4', '6288056'], ['settle', 'b18c3c52c79e916118341d558bf9b3f3c33ab5443a74eb259eaba148486f0b0f', '6288063'], ['withdraw', '3a317185478d093368a78b750a66d2826f52febc33e2e6f49e744874eea8aff5', '6288064'], ['propose-upgrade-ml-dsa', '883b0ff58dab52524a2f41b75d57e919e22eacde55fda756e7b31daf345730a2', '6288066'], ['cancel-upgrade', 'b24d49facc339a9ae2463ba9a9f98a6c437f0919ab76d44b8c759cf407c91c8b', '6288067']],
    },
}


# Transaction position inside its ledger for the three transactions
# whose Horizon effects are saved, named in the descriptor like their
# hashes and ledgers. Stellar's total order id is
# ledger << 32 | transaction index << 12 | operation order, so with
# these named the RPC event id, every effect id and every paging token
# are derived and checked whole, never accepted as arbitrary text.
# The settlement index is also stated by its saved RPC event, which
# must agree.
EFFECT_TX_INDEX = {
    "original": {"mint-testdollar-b": 14, "settle": 7, "withdraw": 20},
    "client": {"mint-testdollar-b": 16, "settle": 19, "withdraw": 24},
    "client-safety": {"mint-testdollar-b": 19, "settle": 6, "withdraw": 11},
}
# Run 3 was collected after its keeper pass (ledgers 6288074-6288085,
# scripts/verify-keeper.py); its collection ledger and the mock
# instance modification window must say so.
COLLECTION_FLOOR_LEDGER = {"client-safety": 6288085}
MANIFEST_BOOL_PATHS = (("transactions", "*", "horizon_successful"),
                       ("reads", "get_lot_1", "cancelled"),
                       ("reads", "mock_is_mock"))


class Fail(Exception):
    pass


def check(cond, message):
    if not cond:
        raise Fail(message)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def read_int(v, what):
    """CLI integers arrive as JSON ints or canonical decimal strings.

    Booleans are not integers here (``True == 1`` in Python is exactly
    the substitution this refuses), and neither are floats, signed or
    zero-padded spellings.
    """
    if is_int(v):
        return v
    check(isinstance(v, str) and v.lstrip("-").isdigit() and v not in ("", "-")
          and str(int(v)) == v,
          f"{what} is not an integer: {v!r}")
    return int(v)


def strict_value_types(value, bool_paths=(), path=()):
    """Refuse floats everywhere and booleans outside their named fields.

    ``bool_paths`` holds tuples of keys with ``"*"`` for any one step, so
    a boolean smuggled into a numeric field (a nonce, a balance, an
    offer list) is refused by type before any equality can accept it.
    """
    if isinstance(value, bool):
        check(any(len(p) == len(path)
                  and all(w == "*" or w == s for w, s in zip(p, path))
                  for p in bool_paths),
              f"boolean where no boolean field is named: {'/'.join(map(str, path))}")
    elif isinstance(value, float):
        raise Fail(f"float where exact values are required: {'/'.join(map(str, path))}")
    elif isinstance(value, dict):
        for k, v in value.items():
            check(isinstance(k, str), "JSON object key is not text")
            strict_value_types(v, bool_paths, path + (k,))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            strict_value_types(v, bool_paths, path + (str(i),))


def strict_b64(s, what):
    check(isinstance(s, str) and s, f"{what} missing")
    try:
        b = base64.b64decode(s, validate=True)
    except Exception:
        raise Fail(f"{what} is not strict base64")
    check(base64.b64encode(b).decode() == s, f"{what} base64 is not canonical")
    return b


def load_strict_json(raw):
    def no_dupes(pairs):
        out = {}
        for k, v in pairs:
            check(k not in out, f"duplicate JSON key {k!r}")
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=no_dupes)


# ---------------------------------------------------------------- strkeys
def _crc16(data):
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def strkey_decode(s, versions=(0x30, 0x10, 0x60, 0xB0)):
    check(isinstance(s, str), "strkey is not text")
    try:
        raw = base64.b32decode(s + "=" * (-len(s) % 8))
    except Exception:
        raise Fail(f"bad strkey {s!r}")
    check(len(raw) >= 3 and raw[0] in versions, f"strkey version in {s!r}")
    check(struct.unpack("<H", raw[-2:])[0] == _crc16(raw[:-2]), f"strkey checksum in {s!r}")
    check(base64.b32encode(raw).decode().rstrip("=") == s, f"strkey spelling in {s!r}")
    return raw[0], raw[1:-2]


def strkey_encode(version, payload):
    raw = bytes([version]) + payload
    return base64.b32encode(raw + struct.pack("<H", _crc16(raw))).decode().rstrip("=")


def account_bytes(s):
    v, p = strkey_decode(s, (0x30,))
    check(len(p) == 32, "account payload")
    return p


def contract_bytes(s):
    v, p = strkey_decode(s, (0x10,))
    check(len(p) == 32, "contract payload")
    return p


# ------------------------------------------------------------------- XDR
class Xdr:
    def __init__(self, b):
        self.b, self.i = b, 0

    def take(self, n):
        check(0 <= n <= len(self.b) - self.i, "truncated XDR")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def u32(self): return struct.unpack(">I", self.take(4))[0]
    def i32(self): return struct.unpack(">i", self.take(4))[0]
    def u64(self): return struct.unpack(">Q", self.take(8))[0]
    def i64(self): return struct.unpack(">q", self.take(8))[0]

    def boolean(self):
        v = self.i32()
        check(v in (0, 1), "XDR bool out of range")
        return bool(v)

    def opaque(self, maxn=None):
        n = self.u32()
        check(maxn is None or n <= maxn, "XDR opaque past its bound")
        v = self.take(n)
        check(self.take(-n % 4) == b"\0" * (-n % 4), "XDR padding is not zero")
        return v

    def string(self, maxn=None):
        try:
            return self.opaque(maxn).decode("utf-8")
        except UnicodeDecodeError:
            raise Fail("XDR string is not utf-8")

    def vec(self, f, maxn=None):
        n = self.u32()
        check(n <= 100000 and (maxn is None or n <= maxn), "XDR vec past its bound")
        return [f(self) for _ in range(n)]

    def opt(self, f):
        return f(self) if self.boolean() else None

    def done(self, what="XDR"):
        check(self.i == len(self.b), f"trailing bytes in {what}")


def _account_id(x):
    check(x.i32() == 0, "account key is not ed25519")
    return x.take(32)


def _muxed(x):
    t = x.i32()
    if t == 0:
        return ("account", x.take(32), None)
    if t == 256:
        i = x.u64()
        return ("account", x.take(32), i)
    raise Fail(f"unknown muxed account type {t}")


def _scaddr(x):
    t = x.i32()
    if t == 0: return ("account", _account_id(x), None)
    if t == 1: return ("contract", x.take(32), None)
    if t == 2:
        i = x.u64(); return ("account", x.take(32), i)
    if t == 3:
        check(x.i32() == 0, "claimable balance id type")
        return ("claimable", x.take(32), None)
    if t == 4: return ("pool", x.take(32), None)
    if t == 5:  # muxed contract: id, then contract hash
        i = x.u64(); return ("contract", x.take(32), i)
    raise Fail(f"unknown SCAddress type {t}")


def _asset(x, trust=False):
    t = x.i32()
    if t == 0: return ("native",)
    if t == 1: return ("a4", x.take(4), _account_id(x))
    if t == 2: return ("a12", x.take(12), _account_id(x))
    if t == 3 and trust: return ("pool", x.take(32))
    raise Fail(f"unknown asset type {t}")


def _executable(x):
    t = x.i32()
    if t == 0: return ("wasm", x.take(32))
    if t == 1: return ("stellar_asset",)
    raise Fail(f"unknown contract executable {t}")


def scval(x):
    t = x.i32()
    if t == 0: return ("bool", x.boolean())
    if t == 1: return ("void", None)
    if t == 2:
        et = x.i32()
        return ("error", (et, x.u32() if et == 0 else x.i32()))
    if t == 3: return ("u32", x.u32())
    if t == 4: return ("i32", x.i32())
    if t == 5: return ("u64", x.u64())
    if t == 6: return ("i64", x.i64())
    if t == 7: return ("timepoint", x.u64())
    if t == 8: return ("duration", x.u64())
    if t == 9: return ("u128", (x.u64() << 64) | x.u64())
    if t == 10: return ("i128", (x.i64() << 64) | x.u64())
    if t in (11, 12):
        v = x.i64() if t == 12 else x.u64()
        for _ in range(3):
            v = (v << 64) | x.u64()
        return ("i256" if t == 12 else "u256", v)
    if t == 13: return ("bytes", x.opaque())
    if t == 14: return ("string", x.string())
    if t == 15: return ("symbol", x.string(32))
    if t == 16: return ("vec", x.opt(lambda x: x.vec(scval)))
    if t == 17: return ("map", x.opt(lambda x: x.vec(lambda x: (scval(x), scval(x)))))
    if t == 18: return ("address", _scaddr(x))
    if t == 19:
        e = _executable(x)
        return ("instance", (e, x.opt(lambda x: x.vec(lambda x: (scval(x), scval(x))))))
    if t == 20: return ("ledger_key_contract_instance", None)
    if t == 21: return ("ledger_key_nonce", x.i64())
    raise Fail(f"unknown SCVal type {t}")


def _invoke_args(x):
    return {"contract": _scaddr(x), "fn": x.string(32), "args": x.vec(scval)}


def _preimage(x):
    start = x.i
    t = x.i32()
    if t == 0:
        v = ("address", _scaddr(x), x.take(32))
    elif t == 1:
        v = ("asset", _asset(x))
    else:
        raise Fail(f"unknown contract id preimage {t}")
    return v + (x.b[start:x.i],)


def _create_args(x):
    return {"preimage": _preimage(x), "executable": _executable(x)}


def _host_fn(x):
    t = x.i32()
    if t == 0: return ("invoke", _invoke_args(x))
    if t == 1: return ("create", _create_args(x))
    if t == 2: return ("upload", x.opaque())
    if t == 3:
        c = _create_args(x); c["ctor"] = x.vec(scval); return ("create_v2", c)
    raise Fail(f"unknown host function {t}")


def _auth_fn(x):
    t = x.i32()
    if t == 0: return ("invoke", _invoke_args(x))
    if t == 1: return ("create", _create_args(x))
    if t == 2:
        c = _create_args(x); c["ctor"] = x.vec(scval); return ("create_v2", c)
    raise Fail(f"unknown authorised function {t}")


def _invocation(x):
    start = x.i
    fn = _auth_fn(x)
    subs = x.vec(_invocation)
    return {"fn": fn, "subs": subs, "raw": x.b[start:x.i]}


def _auth_entry(x):
    t = x.i32()
    if t == 0:
        cred = ("source",)
    elif t in (1, 2):
        # 1 is the first address credential, 2 the form whose signed
        # preimage also names the address; the fields are the same.
        start = x.i
        who = _scaddr(x)
        who_raw = x.b[start:x.i]
        cred = ("address", who, x.i64(), x.u32(), scval(x), t, who_raw)
    else:
        raise Fail(f"unknown credentials {t}")
    return {"cred": cred, "root": _invocation(x)}


def _ledger_key(x):
    t = x.i32()
    if t == 0: return ("account", _account_id(x))
    if t == 1: return ("trustline", _account_id(x), _asset(x, trust=True))
    if t == 2: return ("offer", _account_id(x), x.i64())
    if t == 3: return ("data", _account_id(x), x.string(64))
    if t == 4:
        check(x.i32() == 0, "claimable balance id type")
        return ("claimable", x.take(32))
    if t == 5: return ("pool", x.take(32))
    if t == 6: return ("contract_data", _scaddr(x), scval(x), x.i32())
    if t == 7: return ("contract_code", x.take(32))
    if t == 8: return ("config_setting", x.i32())
    if t == 9: return ("ttl", x.take(32))
    raise Fail(f"unknown ledger key {t}")


def _signer_key(x):
    t = x.i32()
    if t in (0, 1, 2): return (t, x.take(32))
    if t == 3: return (t, x.take(32), x.opaque(64))
    raise Fail(f"unknown signer key {t}")


def _preconditions(x):
    t = x.i32()
    if t == 0: return None
    if t == 1: return ("time", x.u64(), x.u64())
    if t == 2:
        return ("v2", x.opt(lambda x: (x.u64(), x.u64())),
                x.opt(lambda x: (x.u32(), x.u32())), x.opt(lambda x: x.i64()),
                x.u64(), x.u32(), x.vec(_signer_key, 2))
    raise Fail(f"unknown preconditions {t}")


def _memo(x):
    t = x.i32()
    if t == 0: return None
    if t == 1: return ("text", x.string(28))
    if t == 2: return ("id", x.u64())
    if t in (3, 4): return (t, x.take(32))
    raise Fail(f"unknown memo {t}")


def _operation(x):
    source = x.opt(_muxed)
    t = x.i32()
    if t == 0:
        body = ("create_account", _account_id(x), x.i64())
    elif t == 6:
        lt = x.i32()
        if lt == 0: line = ("native",)
        elif lt == 1: line = ("a4", x.take(4), _account_id(x))
        elif lt == 2: line = ("a12", x.take(12), _account_id(x))
        elif lt == 3: line = ("pool_share", _asset(x), _asset(x), x.i32())
        else: raise Fail(f"unknown trust line asset {lt}")
        body = ("change_trust", line, x.i64())
    elif t == 24:
        body = ("invoke_host", _host_fn(x), x.vec(_auth_entry))
    elif t == 25:
        # ExtendFootprintTTLOp is an extension point, then extendTo.
        check(x.i32() == 0, "unknown extend footprint extension")
        body = ("extend_footprint_ttl", x.u32())
    elif t == 26:
        check(x.i32() == 0, "unknown restore footprint extension")
        body = ("restore_footprint",)
    else:
        raise Fail(f"operation type {t} is outside the journey schema this reader knows")
    return {"source": source, "type": t, "body": body}


def parse_envelope(b):
    x = Xdr(b)
    check(x.i32() == 2, "envelope is not a plain transaction envelope")
    start = x.i
    tx = {"source": _muxed(x), "fee": x.u32(), "seq": x.i64(),
          "cond": _preconditions(x), "memo": _memo(x)}
    tx["ops"] = x.vec(_operation, 100)
    ext = x.i32()
    check(ext in (0, 1), f"unknown transaction extension {ext}")
    if ext == 1:
        check(x.i32() == 0, "unknown Soroban transaction data extension")
        read_only, read_write = x.vec(_ledger_key), x.vec(_ledger_key)
        tx["soroban"] = {"read_only": read_only, "read_write": read_write,
                         "instructions": x.u32(), "read_bytes": x.u32(),
                         "write_bytes": x.u32(), "resource_fee": x.i64()}
    else:
        tx["soroban"] = None
    tx["raw"] = b[start:x.i]
    tx["sigs"] = x.vec(lambda x: (x.take(4), x.opaque(64)), 20)
    x.done("transaction envelope")
    return tx


def parse_result(b):
    x = Xdr(b)
    fee = x.i64()
    code = x.i32()
    check(code == 0, f"transaction result code {code}, not success")
    results = []
    for _ in range(x.u32()):
        check(x.i32() == 0, "operation result is not inner")
        t = x.i32()
        if t in (0, 6, 25, 26):
            check(x.i32() == 0, f"operation {t} result is not success")
            results.append((t, None))
        elif t == 24:
            check(x.i32() == 0, "invoke host function result is not success")
            results.append((t, x.take(32)))
        else:
            raise Fail(f"result for operation type {t} is outside the journey schema")
    check(x.i32() == 0, "unknown transaction result extension")
    x.done("transaction result")
    return {"fee_charged": fee, "results": results}


def parse_header(b):
    x = Xdr(b)
    protocol = x.u32()
    previous = x.take(32)
    x.take(32)                                   # tx set hash
    close = x.u64()
    for _ in range(x.u32()):
        x.opaque()                               # upgrades
    arm = x.i32()
    ms = None

    def signature():
        check(x.i32() == 0, "ledger close node id is not ed25519")
        x.take(32)
        check(len(x.opaque(64)) == 64, "ledger close signature length")

    if arm == 0:
        pass
    elif arm == 1:
        signature()
    elif arm == 2:
        x.take(64); x.u32(); signature()
    elif arm == 3:
        ms = x.u64(); signature()
    elif arm == 4:
        ms = x.u64(); x.take(64); x.u32(); signature()
    else:
        raise Fail(f"unknown StellarValue arm {arm}")
    x.take(64)                                   # tx set result and bucket list hashes
    seq = x.u32()
    x.i64(); x.i64(); x.u32(); x.u64()           # coins, fee pool, inflation, id pool
    x.u32(); x.u32(); x.u32()                    # base fee, base reserve, max tx set
    x.take(128)                                  # skip list
    check(x.i32() == 0, "unknown ledger header extension")
    x.done("ledger header")
    if ms is not None:
        check(ms // 1000 == close, "header millisecond close disagrees with whole seconds")
    return {"protocol": protocol, "previous": previous, "sequence": seq,
            "close_s": close, "close_ms": ms, "arm": arm,
            "hash": hashlib.sha256(b).digest()}


def parse_contract_event(b):
    x = Xdr(b)
    check(x.i32() == 0, "unknown contract event extension")
    contract = x.take(32) if x.boolean() else None
    kind = x.i32()
    check(x.i32() == 0, "unknown contract event body")
    topics = x.vec(scval)
    data = scval(x)
    x.done("contract event")
    return {"contract": contract, "type": kind, "topics": topics, "data": data}


def parse_transaction_event(b):
    x = Xdr(b)
    stage = x.i32()
    rest = b[x.i:]
    return {"stage": stage, "event": parse_contract_event(rest)}


# ------------------------------------------------- Ed25519, pure Python
_P = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = (-121665 * pow(121666, _P - 2, _P)) % _P
_I = pow(2, (_P - 1) // 4, _P)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P:
        x = x * _I % _P
    check((x * x - xx) % _P == 0, "ed25519 point is not on the curve")
    return x


_By = 4 * pow(5, _P - 2, _P) % _P
_Bx = _xrecover(_By)
if _Bx & 1:
    _Bx = _P - _Bx
_B = (_Bx, _By, 1, _Bx * _By % _P)
_O = (0, 1, 1, 0)


def _add(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % _P
    b = (y1 + x1) * (y2 + x2) % _P
    c = 2 * _D * t1 * t2 % _P
    d = 2 * z1 * z2 % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(p, e):
    q = _O
    while e:
        if e & 1:
            q = _add(q, p)
        p = _add(p, p)
        e >>= 1
    return q


def _decode_point(s):
    check(len(s) == 32, "ed25519 point length")
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= 2**255 - 1
    check(y < _P, "ed25519 y out of range")
    x = _xrecover(y)
    if (x & 1) != sign:
        x = _P - x
    check((-x * x + y * y - 1 - _D * x * x * y * y) % _P == 0, "ed25519 curve equation")
    return (x, y, 1, x * y % _P)


@lru_cache(maxsize=None)
def ed_verify(pub, msg, sig):
    try:
        check(len(sig) == 64, "ed25519 signature length")
        r, a = _decode_point(sig[:32]), _decode_point(pub)
        s = int.from_bytes(sig[32:], "little")
        check(s < _L, "ed25519 S out of range")
        h = int.from_bytes(hashlib.sha512(sig[:32] + pub + msg).digest(), "little")
        left, right = _mul(_B, s), _add(r, _mul(a, h))
        return ((left[0] * right[2] - right[0] * left[2]) % _P == 0
                and (left[1] * right[2] - right[1] * left[2]) % _P == 0)
    except Fail:
        return False


# ------------------------------------------------------------- verification
NETWORK_ID = hashlib.sha256(PASSPHRASE.encode()).digest()
TX_KEYS = {"label", "hash", "ledger", "rpc_status", "horizon_successful",
           "created_at", "fee_charged", "source_account", "envelope_xdr",
           "result_xdr", "result_meta_xdr", "events"}
COMMON_KEYS = {"what", "network_passphrase", "rpc", "horizon",
               "collected_at_utc", "contracts", "accounts", "wasm",
               "dated_price", "transactions", "ledger_headers",
               "settle_events", "effects", "reads", "balances_at_collection",
               "storage_lifetimes_at_collection"}
EXTRA_KEYS = {"run", "asset", "w_payout", "source_summary",
              "transaction_count_reconciliation", "summary_only"}


def canon(label):
    return label.replace("_", "-")


def arg(v, kind, what):
    check(isinstance(v, tuple) and v[0] == kind, f"{what} is not {kind}: {v!r}")
    return v[1]


def sc_map(v, what):
    entries = arg(v, "map", what)
    check(entries is not None, f"{what} map is empty")
    out = {}
    for k, val in entries:
        name = arg(k, "symbol", f"{what} key")
        check(name not in out, f"{what} repeats {name}")
        out[name] = val
    return out


def iso_s(text):
    check(isinstance(text, str), "timestamp is not text")
    try:
        return int(datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ")
                   .replace(tzinfo=timezone.utc).timestamp())
    except ValueError:
        raise Fail(f"bad UTC timestamp {text!r}")


def amount_units(text):
    check(isinstance(text, str) and text.count(".") <= 1, f"bad amount {text!r}")
    whole, _, frac = text.partition(".")
    check(whole.isdigit() and (frac == "" or frac.isdigit()) and len(frac) <= 7,
          f"bad amount {text!r}")
    return int(whole) * 10_000_000 + int(frac.ljust(7, "0") or 0)


def reference_value(price_raw, karat, gross_mg):
    return price_raw * gross_mg * karat * 10_000 // (24 * 311_034_768 * 10)


def verify(m, run_name, spec):
    """Check one manifest dict against its descriptor; return the facts.

    The file digest is checked by the caller, never here, so the mutation
    self-test proves the contents are refused on their own terms.
    """
    check(isinstance(m, dict), "manifest is not an object")
    strict_value_types(m, MANIFEST_BOOL_PATHS)
    # Exact key set per run: a run with a source summary must carry its
    # summary-only section and reconciliation, and the original run,
    # which has no summary, may not invent one.
    want_keys = COMMON_KEYS | EXTRA_KEYS if "summary_file" in spec else COMMON_KEYS
    check(set(m) == want_keys,
          f"manifest keys moved: {sorted(set(m) ^ want_keys)}")
    check(m["network_passphrase"] == PASSPHRASE, "wrong network")
    check(m["rpc"] == RPC and m["horizon"] == HORIZON, "endpoints moved")
    check(m["contracts"] == spec["contracts"], "contract identities moved")
    check(m["accounts"] == spec["accounts"], "account identities moved")
    check(m["wasm"] == WASM, "WASM hashes moved")
    collected_s = iso_s(m["collected_at_utc"])
    price_raw, price_ts = spec["price_raw"], spec["price_ts"]
    price = m["dated_price"]
    check(price["price_raw_8dp_usd_per_xaum_token"] == price_raw
          and price["timestamp"] == price_ts, "dated price record moved")
    if "run" in m:
        check(m["run"] == run_name, "manifest names another run")
    if "asset" in m:
        check(m["asset"] == {"code": "TESTDOLLAR", "issuer": spec["accounts"]["admin"]},
              "asset record moved")

    acct = {n: account_bytes(s) for n, s in spec["accounts"].items()}
    con = {n: contract_bytes(s) for n, s in spec["contracts"].items()}
    ref_token = contract_bytes(REFERENCE_TOKEN)
    A = lambda n, i=None: ("account", acct[n], i)          # noqa: E731
    C = lambda n, i=None: ("contract", con[n], i)          # noqa: E731
    dollar = ("a12", b"TESTDOLLAR\0\0", acct["admin"])

    rows = m["transactions"]
    check(isinstance(rows, list)
          and all(isinstance(t, dict) and is_int(t.get("ledger")) for t in rows),
          "transactions is not a list of rows with integer ledgers")
    check([(t.get("label"), t.get("hash"), str(t.get("ledger"))) for t in rows]
          == [tuple(r) for r in spec["rows"]],
          "transaction set, order or ledgers moved")
    check(len({t["hash"] for t in rows}) == len(rows) == 27, "hashes not 27 unique")

    headers = {}
    check(set(m["ledger_headers"]) == {str(t["ledger"]) for t in rows},
          "ledger header set does not match the transaction ledgers")
    for key, h in m["ledger_headers"].items():
        check(set(h) == {"header_xdr", "closed_at", "protocol_version"},
              f"header {key} keys moved")
        parsed = parse_header(strict_b64(h["header_xdr"], f"header {key}"))
        check(parsed["sequence"] == int(key), f"header {key} sequence")
        check(is_int(h["protocol_version"])
              and parsed["protocol"] == h["protocol_version"] == 30,
              f"header {key} protocol")
        check(parsed["close_s"] == iso_s(h["closed_at"]), f"header {key} close time")
        check(parsed["close_ms"] is not None, f"header {key} has no millisecond close")
        headers[int(key)] = parsed
    chained = 0
    for seq in sorted(headers):
        if seq + 1 in headers:
            check(headers[seq + 1]["previous"] == headers[seq]["hash"],
                  f"header {seq + 1} does not chain to {seq}")
            chained += 1
    times = [headers[s]["close_ms"] for s in sorted(headers)]
    check(times == sorted(times) and len(set(times)) == len(times),
          "millisecond closes do not rise with sequence")
    # Capture chronology: a collection cannot predate the transactions
    # it holds, the price it seeds from, or (run 3) the keeper pass its
    # reads were taken after. The collection ledger is checked with
    # the lifetimes below.
    check(collected_s >= max(h["close_s"] for h in headers.values()),
          "collection time predates its own transactions")
    check(price_ts <= min(h["close_s"] for h in headers.values()),
          "dated price is after the journey it priced")

    txs = {}
    total_fee = 0
    for t in rows:
        label = canon(t["label"])
        check(set(t) == TX_KEYS, f"{label} row keys moved: {sorted(set(t) ^ TX_KEYS)}")
        check(t["rpc_status"] == "SUCCESS" and t["horizon_successful"] is True,
              f"{label} not successful in both records")
        check(is_int(t["ledger"]) and is_int(t["fee_charged"]) and t["fee_charged"] > 0,
              f"{label} ledger or fee")
        check(t["created_at"] == m["ledger_headers"][str(t["ledger"])]["closed_at"],
              f"{label} created_at disagrees with its header")
        env = parse_envelope(strict_b64(t["envelope_xdr"], f"{label} envelope"))
        digest = hashlib.sha256(NETWORK_ID + struct.pack(">i", 2) + env["raw"]).digest()
        check(digest.hex() == t["hash"], f"{label} envelope does not hash to its row")
        check(env["source"][0] == "account" and env["source"][2] is None,
              f"{label} source shape")
        check(strkey_encode(0x30, env["source"][1]) == t["source_account"],
              f"{label} source account row disagrees with the envelope")
        check(any(hint == env["source"][1][-4:] and ed_verify(env["source"][1], digest, sig)
                  for hint, sig in env["sigs"]),
              f"{label} has no valid source Ed25519 signature")
        check(len(env["ops"]) == 1, f"{label} is not one operation")
        if env["ops"][0]["source"] is not None:
            op_source = env["ops"][0]["source"]
            check(op_source[0] == "account"
                  and any(hint == op_source[1][-4:]
                          and ed_verify(op_source[1], digest, sig)
                          for hint, sig in env["sigs"]),
                  f"{label} operation source has no valid Ed25519 signature")
        result = parse_result(strict_b64(t["result_xdr"], f"{label} result"))
        check(result["fee_charged"] == t["fee_charged"],
              f"{label} result fee disagrees with the Horizon fee row")
        check(env["fee"] >= t["fee_charged"], f"{label} charged past its signed fee")
        check([r[0] for r in result["results"]] == [env["ops"][0]["type"]],
              f"{label} result operation does not match the envelope")
        if env["ops"][0]["type"] == 24:
            check(result["results"][0][1] not in (None, b"\0" * 32),
                  f"{label} host result hash missing")
            check(env["soroban"] is not None, f"{label} has no Soroban resources")
        meta = strict_b64(t["result_meta_xdr"], f"{label} result metadata")
        check(len(meta) > 4 and struct.unpack(">i", meta[:4])[0] == 4,
              f"{label} result metadata is not version 4")
        events = t["events"]
        check(isinstance(events, dict)
              and set(events) == {"transactionEventsXdr", "contractEventsXdr"},
              f"{label} events shape")
        contract_events = []
        for s in events["transactionEventsXdr"] or []:
            b = strict_b64(s, f"{label} transaction event")
            parse_transaction_event(b)
            check(b in meta, f"{label} transaction event is not in its metadata")
        groups = events["contractEventsXdr"] or []
        check(len(groups) == 1, f"{label} contract event groups")
        for s in groups[0]:
            b = strict_b64(s, f"{label} contract event")
            contract_events.append(parse_contract_event(b))
            check(b in meta, f"{label} contract event is not in its metadata")
        # Authorisation signatures, where an address credential carries one.
        if env["ops"][0]["type"] == 24:
            for entry in env["ops"][0]["body"][2]:
                if entry["cred"][0] != "address":
                    continue
                _, who, nonce, expires, signature, form, who_raw = entry["cred"]
                check(who[0] == "account" and expires >= t["ledger"],
                      f"{label} authorisation account or expiry")
                signers = arg(signature, "vec", f"{label} authorisation signature")
                check(signers and len(signers) == 1, f"{label} authorisation signers")
                fields = sc_map(signers[0], f"{label} authorisation signer")
                check(arg(fields["public_key"], "bytes", "public key") == who[1],
                      f"{label} authorisation key is not the credential account")
                # Form 1 signs envelope type 9; form 2 signs type 10,
                # which also names the credential address.
                payload = hashlib.sha256(
                    struct.pack(">i", 9 if form == 1 else 10) + NETWORK_ID
                    + struct.pack(">qI", nonce, expires)
                    + (who_raw if form == 2 else b"")
                    + entry["root"]["raw"]).digest()
                check(ed_verify(who[1], payload,
                                arg(fields["signature"], "bytes", "signature")),
                      f"{label} authorisation signature does not verify")
        total_fee += t["fee_charged"]
        txs[label] = {**t, "env": env, "result": result,
                      "contract_events": contract_events,
                      "close_s": headers[t["ledger"]]["close_s"]}

    def body(label):
        return txs[label]["env"]["ops"][0]["body"]

    def invoke(label, contract, fn):
        b = body(label)
        check(b[0] == "invoke_host" and b[1][0] == "invoke", f"{label} is not a contract call")
        call = b[1][1]
        check(call["contract"] == contract and call["fn"] == fn,
              f"{label} calls {call['fn']} on the wrong contract")
        return call["args"], b[2]

    def source_is(label, name):
        check(txs[label]["env"]["source"] == A(name), f"{label} source is not {name}")

    # ---- signed intent, step by step
    for name in ("admin", "seller", "refiner-a", "refiner-b"):
        b = body(f"friendbot-{name}")
        check(b[0] == "create_account"
              and b[1] == acct[name.replace("-", "_")] and b[2] > 0,
              f"friendbot-{name} does not fund that account")
    for label, name in (("mock", "labelled_mock"), ("payout", "payout_account"),
                        ("karatbid", "karatbid")):
        b = body(f"{label}-wasm-upload")
        check(b[0] == "invoke_host" and b[1][0] == "upload", f"{label} upload shape")
        wasm = b[1][1]
        check(len(wasm) == WASM_SIZES[name]
              and hashlib.sha256(wasm).hexdigest() == WASM[name],
              f"{label} uploaded bytes do not match the build table")
        d = body(f"{label}-deploy")
        check(d[0] == "invoke_host" and d[1][0] in ("create", "create_v2"),
              f"{label} deploy shape")
        create = d[1][1]
        check(create["executable"] == ("wasm", bytes.fromhex(WASM[name])),
              f"{label} deploy executable")
        check(not create.get("ctor"), f"{label} deploy carries constructor arguments")
        derived = hashlib.sha256(struct.pack(">i", 8) + NETWORK_ID
                                 + create["preimage"][-1]).digest()
        check(derived == con[name], f"{label} contract id does not derive from its preimage")
    sac = body("testdollar-sac-deploy")
    check(sac[0] == "invoke_host" and sac[1][0] in ("create", "create_v2"), "SAC deploy shape")
    check(sac[1][1]["preimage"][:2] == ("asset", dollar)
          and sac[1][1]["executable"] == ("stellar_asset",), "SAC asset or executable")
    check(hashlib.sha256(struct.pack(">i", 8) + NETWORK_ID
                         + sac[1][1]["preimage"][-1]).digest() == con["testdollar"],
          "TESTDOLLAR id does not derive from its issuer")

    args, _ = invoke("mock-init", C("labelled_mock"), "init")
    source_is("mock-init", "admin")
    check(args == [("address", A("admin")), ("address", ("contract", ref_token, None))],
          "mock init arguments")
    args, _ = invoke("payout-init", C("payout_account"), "init")
    source_is("payout-init", "seller")
    check(args == [("address", A("seller"))], "payout owner in the signed init")
    args, _ = invoke("karatbid-init", C("karatbid"), "init")
    source_is("karatbid-init", "admin")
    check(args[:5] == [("address", A("admin")), ("address", C("labelled_mock")),
                       ("address", ("contract", ref_token, None)),
                       ("address", C("testdollar")), ("u64", 43200)],
          "KaratBid init arguments")
    pq_key = arg(args[5], "bytes", "upgrade public key")
    check(len(pq_key) == 1312, "ML-DSA-44 public key length")
    args, _ = invoke("mock-set-price", C("labelled_mock"), "set_price")
    source_is("mock-set-price", "admin")
    check(args == [("i128", price_raw), ("u64", price_ts)],
          "signed mock seed is not the dated price record")
    for name in ("seller", "refiner-a", "refiner-b"):
        source_is(f"trust-{name}", name.replace("-", "_"))
        b = body(f"trust-{name}")
        check(b[0] == "change_trust" and b[1] == dollar and b[2] > 0,
              f"trust-{name} line")

    args, _ = invoke("create-lot-w", C("karatbid"), "create_lot_with_payout")
    source_is("create-lot-w", "seller")
    check(args[0] == ("address", A("seller")), "lot seller")
    check(args[1] == ("address", C("payout_account", 1)), "lot W payout or id")
    batches = arg(args[2], "vec", "lot batches")
    check(batches and len(batches) == 1, "lot batch count")
    batch = sc_map(batches[0], "lot batch")
    karat = arg(batch["karat"], "u32", "karat")
    gross_mg = arg(batch["gross_mg"], "u64", "gross mg")
    duration = arg(args[3], "u64", "lot duration")
    check((karat, gross_mg, duration) == (18, 100_000, 86_400), "signed lot terms")
    reference = reference_value(price_raw, karat, gross_mg)
    created = txs["create-lot-w"]["close_s"]
    check(0 <= created - price_ts <= 43_200, "mock seed age at lot creation")
    lot_expiry = created + duration

    offers = {}
    for label, who in (("offer-a", "refiner_a"), ("offer-b", "refiner_b")):
        args, _ = invoke(label, C("karatbid"), "place_offer")
        source_is(label, who)
        check(args[0] == ("address", A(who)), f"{label} buyer")
        check(args[1:3] == [("u64", 1), ("u32", 0)], f"{label} lot or batch")
        bps = arg(args[3], "u32", "payout bps")
        refining, handling, assay = (arg(args[i], "i128", "deduction") for i in (4, 5, 6))
        expires = arg(args[7], "u64", "offer expiry")
        check(expires == lot_expiry, f"{label} expiry is not the lot expiry")
        net = reference * bps // 10_000 - refining - handling - assay
        offers[who] = {"bps": bps, "refining": refining, "handling": handling,
                       "assay": assay, "expires": expires, "net": net}
    check((offers["refiner_a"]["bps"], offers["refiner_b"]["bps"]) == (9500, 9200),
          "signed payout bps pair")
    check(offers["refiner_b"]["net"] > offers["refiner_a"]["net"],
          "derived nets do not rank B first")
    net_b = offers["refiner_b"]["net"]

    args, _ = invoke("mint-testdollar-b", C("testdollar"), "mint")
    source_is("mint-testdollar-b", "admin")
    check(args == [("address", A("refiner_b")), ("i128", net_b)], "mint arguments")
    args, _ = invoke("accept", C("karatbid"), "accept_offer")
    source_is("accept", "seller")
    check(args == [("address", A("seller")), ("u64", 2)], "acceptance arguments")
    args, auth = invoke("settle", C("karatbid"), "settle")
    source_is("settle", "seller")
    check(args == [("u64", 2)], "settlement offer")
    check(txs["settle"]["close_s"] < lot_expiry, "settlement after lot expiry")
    buyer_entries = [e for e in auth if e["cred"][0] == "address"]
    check(len(buyer_entries) == 1 and buyer_entries[0]["cred"][1] == A("refiner_b"),
          "settlement buyer authorisation entry")
    root = buyer_entries[0]["root"]
    check(root["fn"][0] == "invoke" and root["fn"][1]["fn"] == "settle"
          and root["fn"][1]["contract"] == C("karatbid")
          and root["fn"][1]["args"] == [("u64", 2)], "buyer authorised another call")
    check(len(root["subs"]) == 1, "buyer authorisation sub-invocations")
    transfer = root["subs"][0]["fn"]
    check(transfer[0] == "invoke" and transfer[1]["contract"] == C("testdollar")
          and transfer[1]["fn"] == "transfer"
          and transfer[1]["args"] == [("address", A("refiner_b")),
                                       ("address", C("payout_account", 1)),
                                       ("i128", net_b)],
          "buyer authorised transfer is not the exact W payment")
    check(any(e["cred"][0] == "source" for e in auth), "seller source authorisation")
    args, _ = invoke("withdraw", C("payout_account"), "withdraw")
    source_is("withdraw", "seller")
    check(args == [("address", C("testdollar")), ("address", A("seller")),
                   ("i128", net_b)], "withdrawal arguments")
    args, _ = invoke("propose-upgrade-ml-dsa", C("karatbid"), "propose_upgrade")
    source_is("propose-upgrade-ml-dsa", "admin")
    check(arg(args[0], "bytes", "proposed WASM").hex() == WASM["karatbid"],
          "proposed upgrade WASM")
    check(len(arg(args[1], "bytes", "ML-DSA signature")) == 2420,
          "ML-DSA-44 signature length")
    args, _ = invoke("cancel-upgrade", C("karatbid"), "cancel_upgrade")
    source_is("cancel-upgrade", "admin")
    check(args == [], "cancel arguments")
    if "summary_file" in spec:
        # Summary-only fields are bound to their source, not trusted:
        # the pinned summary file is re-read, its digest and strict
        # JSON checked, and the carried fields and the transaction
        # count reconciliation must be exactly what it says. That
        # proves faithful carriage, never that the cancelled pending
        # state or the refused simulation was re-observed.
        check(m["source_summary"] == {"file": spec["summary_file"],
                                      "sha256": spec["summary_sha256"]},
              "source summary record moved")
        raw = (ROOT / spec["summary_file"]).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == spec["summary_sha256"],
              "source summary digest moved")
        summary = load_strict_json(raw)
        hashes = [t["hash"] for t in summary["transactions"].values()]
        check(sorted(hashes) == sorted(t["hash"] for t in rows),
              "source summary transactions are not this run")
        recon = m["transaction_count_reconciliation"]
        check(isinstance(recon, dict)
              and recon.get("named_transaction_rows") == len(summary["transactions"])
              and is_int(recon.get("named_transaction_rows"))
              and recon.get("unique_transaction_hashes") == len(set(hashes))
              and is_int(recon.get("unique_transaction_hashes"))
              and recon.get("ms_audit_lines")
              == len(summary["ms_audit"].strip().splitlines())
              and is_int(recon.get("ms_audit_lines"))
              and "duplicate_settle" in str(recon.get("twenty_eighth_named_step", ""))
              and "simulation" in str(recon.get("twenty_eighth_named_step", "")),
              "transaction count reconciliation disagrees with its source")
        carried = m["summary_only"]
        check(isinstance(carried, dict)
              and set(carried) == {"bound", "pending_upgrade_seen", "duplicate_settle"}
              and isinstance(carried["bound"], str) and carried["bound"]
              and carried["pending_upgrade_seen"] == summary["pending_upgrade_seen"]
              and carried["duplicate_settle"] == summary["duplicate_settle"],
              "summary-only fields disagree with their source summary")
        seen = carried["pending_upgrade_seen"]
        check(seen["wasm_hash"] == WASM["karatbid"] and is_int(seen["eta"])
              and seen["eta"] == txs["propose-upgrade-ml-dsa"]["close_s"] + 86_400,
              "summary pending proposal disagrees with the signed proposal ledger")

    # ---- observed outcomes: events
    asset_text = f"TESTDOLLAR:{spec['accounts']['admin']}"

    def token_event(label, topics, data):
        found = txs[label]["contract_events"]
        check(len(found) == 1 and found[0]["contract"] == con["testdollar"]
              and found[0]["type"] == 1 and found[0]["topics"] == topics
              and found[0]["data"] == data, f"{label} token event")

    token_event("mint-testdollar-b",
                [("symbol", "mint"), ("address", A("refiner_b")),
                 ("string", asset_text)], ("i128", net_b))
    settle_topics = [("symbol", "transfer"), ("address", A("refiner_b")),
                     ("address", C("payout_account")), ("string", asset_text)]
    settle_data = ("map", [(("symbol", "amount"), ("i128", net_b)),
                           (("symbol", "to_muxed_id"), ("u64", 1))])
    token_event("settle", settle_topics, settle_data)
    token_event("withdraw",
                [("symbol", "transfer"), ("address", C("payout_account")),
                 ("address", A("seller")), ("string", asset_text)], ("i128", net_b))

    events = m["settle_events"]
    check(isinstance(events, list) and len(events) == 1,
          "settlement event record is not exactly one event")
    e = events[0]
    settle_index = EFFECT_TX_INDEX[run_name]["settle"]
    check(set(e) == {"type", "ledger", "ledgerClosedAt", "contractId", "id",
                     "operationIndex", "transactionIndex", "txHash", "topic",
                     "value"}
          and e["type"] == "contract" and e["contractId"] == spec["contracts"]["testdollar"]
          and e["txHash"] == txs["settle"]["hash"]
          and is_int(e["ledger"]) and e["ledger"] == txs["settle"]["ledger"]
          and e["ledgerClosedAt"] == txs["settle"]["created_at"]
          and is_int(e["transactionIndex"])
          and e["transactionIndex"] == settle_index
          and is_int(e["operationIndex"]) and e["operationIndex"] == 0
          and e["id"] == f"{(e['ledger'] << 32) | (settle_index << 12):019d}-0000000000",
          "settlement event does not belong to the settlement transaction")
    topics = []
    for s in e["topic"]:
        x = Xdr(strict_b64(s, "event topic")); topics.append(scval(x)); x.done("event topic")
    x = Xdr(strict_b64(e["value"], "event value"))
    value = scval(x); x.done("event value")
    check(topics == settle_topics and value == settle_data,
          "RPC settlement event disagrees with the metadata event")

    # ---- observed outcomes: effects
    check(set(m["effects"]) == {"mint-testdollar-b", "settle", "withdraw"},
          "effects record set")

    effect_type_i = {"account_credited": 2, "account_debited": 3,
                     "contract_credited": 96, "contract_debited": 97}

    def effect_rows(label):
        out = []
        # Operation order 1 in the total order id: these are
        # one-operation transactions, and the effects of that
        # operation are numbered from 1 in saved order.
        base = (txs[label]["ledger"] << 32) \
            | (EFFECT_TX_INDEX[run_name][label] << 12) | 1
        for i, r in enumerate(m["effects"][label], 1):
            check(r["created_at"] == txs[label]["created_at"]
                  and r["asset_code"] == "TESTDOLLAR"
                  and r["asset_issuer"] == spec["accounts"]["admin"]
                  and r["asset_type"] == "credit_alphanum12"
                  and r["id"] == f"{base:019d}-{i:010d}"
                  and r["paging_token"] == f"{base}-{i}"
                  and is_int(r["type_i"])
                  and r["type_i"] == effect_type_i.get(r["type"]),
                  f"{label} effect asset, time or derived id")
            out.append((r["type"], r.get("account"), r.get("contract"),
                        r.get("contract_muxed"), r.get("contract_muxed_id"),
                        amount_units(r["amount"])))
        return out

    seller, buyer = spec["accounts"]["seller"], spec["accounts"]["refiner_b"]
    payout = spec["contracts"]["payout_account"]
    w_payout = strkey_encode(0xB0, con["payout_account"] + struct.pack(">Q", 1))
    check(effect_rows("mint-testdollar-b")
          == [("account_credited", buyer, None, None, None, net_b)], "mint effects")
    check(effect_rows("settle")
          == [("account_debited", buyer, None, None, None, net_b),
              ("contract_credited", seller, payout, w_payout, "1", net_b)],
          "settlement effects")
    check(effect_rows("withdraw")
          == [("contract_debited", seller, payout, None, None, net_b),
              ("account_credited", seller, None, None, None, net_b)],
          "withdrawal effects")
    if "w_payout" in m:
        check(m["w_payout"] == w_payout, "W payout record")

    # ---- observed outcomes: reads, balances, lifetimes
    reads = m["reads"]
    check(set(reads) == {"config", "get_lot_1", "get_offer_1", "get_offer_2",
                         "batch_offers_1_0", "best_offer_after_sale",
                         "upgrade_nonce", "pending_upgrade",
                         "live_reference_at_collection", "mock_is_mock",
                         "payout_owner"}, "contract read set")
    cfg = reads["config"]
    check(cfg["admin"] == spec["accounts"]["admin"]
          and cfg["oracle"] == spec["contracts"]["labelled_mock"]
          and cfg["reference_token"] == REFERENCE_TOKEN
          and cfg["settlement_token"] == spec["contracts"]["testdollar"]
          and cfg["max_age_secs"] == 43200
          and cfg["upgrade_pq_key"] == pq_key.hex(), "config read")
    lot = reads["get_lot_1"]
    check(lot["seller"] == seller and lot["payout"] == payout
          and lot["payout_id"] == 1 and lot["payout_strkey"] == w_payout
          and lot["cancelled"] is False
          and read_int(lot["snapshot_price_raw"], "snapshot price") == price_raw
          and lot["snapshot_timestamp"] == price_ts
          and lot["created_at"] == created and lot["expires_at"] == lot_expiry,
          "lot read")
    check(len(lot["batches"]) == 1, "lot batch count in the read")
    b0 = lot["batches"][0]
    check(b0["status"] == "Sold" and b0["accepted_offer"] == 2
          and b0["karat"] == karat and b0["gross_mg"] == gross_mg
          and read_int(b0["reference"], "reference") == reference, "sold batch read")
    for key, who, status in (("get_offer_1", "refiner_a", "Live"),
                             ("get_offer_2", "refiner_b", "Settled")):
        o, signed = reads[key], offers[who]
        check(o["buyer"] == spec["accounts"][who] and o["status"] == status
              and o["lot_id"] == 1 and o["batch_index"] == 0
              and o["payout_bps"] == signed["bps"]
              and o["expires_at"] == signed["expires"]
              and read_int(o["refining"], "refining") == signed["refining"]
              and read_int(o["handling"], "handling") == signed["handling"]
              and read_int(o["assay"], "assay") == signed["assay"]
              and read_int(o["net"], "net") == signed["net"], f"{key} read")
    check(all(is_int(v) for v in reads["batch_offers_1_0"])
          and reads["batch_offers_1_0"] == [1, 2], "batch offer list")
    check(is_int(reads["best_offer_after_sale"])
          and reads["best_offer_after_sale"] == 0, "a sold batch has no winner")
    check(is_int(reads["upgrade_nonce"]) and reads["upgrade_nonce"] == 1
          and reads["pending_upgrade"] is None,
          "final upgrade nonce or pending state")
    check(reads["mock_is_mock"] is True, "mock label")
    check(reads["payout_owner"] == seller, "payout owner read")
    live_ref = reads["live_reference_at_collection"]
    check((isinstance(live_ref, dict) and set(live_ref) == {"unavailable"})
          or (read_int(live_ref["price"], "live price") == price_raw
              and live_ref["timestamp"] == price_ts),
          "live reference at collection is neither the seed nor named unavailable")
    check(all(is_int(v) for v in m["balances_at_collection"].values())
          and m["balances_at_collection"] == {"seller": net_b, "refiner_a": 0,
                                              "refiner_b": 0, "payout": 0,
                                              "karatbid": 0}, "final balances")
    ttl = m["storage_lifetimes_at_collection"]
    want_ttl = {f"{n}-instance" for n in spec["contracts"]} \
        | {f"{n}-code" for n in WASM} \
        | {"lot-1", "offer-1", "offer-2", "batch-offers-1-0"}
    check(set(ttl) == {"latest_ledger", "entries"}
          and set(ttl["entries"]) == want_ttl and is_int(ttl["latest_ledger"]),
          "storage lifetime entry set")
    check(ttl["latest_ledger"] >= max(t["ledger"] for t in rows)
          and ttl["latest_ledger"] >= COLLECTION_FLOOR_LEDGER.get(run_name, 0),
          "collection ledger predates the work it read")
    # Modification windows from this run's own signed transactions. A
    # lifetime extension moves live-until, not last-modified, so an
    # entry modified before it existed or after the last transaction
    # that could write it is refused. Code entries are shared by hash
    # and may predate this run, never its upload. Run 3's mock
    # instance was written again by the keeper re-seed.
    led = {label: txs[label]["ledger"] for label in txs}
    windows = {
        "karatbid-instance": (led["karatbid-deploy"], led["cancel-upgrade"]),
        "labelled_mock-instance": (led["mock-deploy"],
                                   COLLECTION_FLOOR_LEDGER.get(
                                       run_name, led["mock-set-price"])),
        "payout_account-instance": (led["payout-deploy"], led["payout-init"]),
        "testdollar-instance": (led["testdollar-sac-deploy"],) * 2,
        "karatbid-code": (1, led["karatbid-wasm-upload"]),
        "labelled_mock-code": (1, led["mock-wasm-upload"]),
        "payout_account-code": (1, led["payout-wasm-upload"]),
        "lot-1": (led["create-lot-w"], led["settle"]),
        "offer-1": (led["offer-a"], led["offer-a"]),
        "offer-2": (led["offer-b"], led["settle"]),
        "batch-offers-1-0": (led["offer-a"], led["offer-b"]),
    }
    check(set(windows) == want_ttl, "modification windows do not cover the entries")
    for name, entry in ttl["entries"].items():
        lo, hi = windows[name]
        check(isinstance(entry, dict)
              and set(entry) == {"live_until_ledger", "last_modified_ledger"}
              and is_int(entry["live_until_ledger"])
              and is_int(entry["last_modified_ledger"])
              and lo <= entry["last_modified_ledger"] <= hi
              and ttl["latest_ledger"] < entry["live_until_ledger"]
              <= ttl["latest_ledger"] + 400_000,
              f"{name} lifetime or modification ledger at collection")
    return {"reference": reference, "net_a": offers["refiner_a"]["net"],
            "net_b": net_b, "total_fee": total_fee, "chained_headers": chained,
            "w_payout": w_payout, "collected_at_utc": m["collected_at_utc"],
            "live_reference": "unavailable at collection"
            if set(live_ref) == {"unavailable"} else "seed still readable at collection"}


# ------------------------------------------------------- read-only network
def rpc(method, params=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                       "params": params or {}}).encode()
    req = urllib.request.Request(RPC, body, {"Content-Type": "application/json",
                                              "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        out = load_strict_json(r.read())
    check("result" in out, f"RPC {method}: {out.get('error')}")
    return out["result"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        return load_strict_json(r.read())


def cli_read(spec, contract, fn, *args):
    cmd = [os.environ.get("STELLAR", "stellar"), "contract", "invoke",
           "--id", contract, "--rpc-url", RPC, "--network-passphrase", PASSPHRASE,
           "--source-account", spec["accounts"]["admin"], "--send=no", "--", fn, *args]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if r.returncode != 0:
        return {"unavailable": (r.stderr or r.stdout).strip()[-300:]}
    text = r.stdout.strip()
    return load_strict_json(text) if text else None


def _enc_opaque(b):
    return struct.pack(">I", len(b)) + b + b"\0" * (-len(b) % 4)


def _enc_symbol(s):
    return struct.pack(">i", 15) + _enc_opaque(s.encode())


def _enc_vec(items):
    return struct.pack(">iiI", 16, 1, len(items)) + b"".join(items)


def ttl_entries(spec):
    """Actual storage lifetimes from RPC; ledger keys encoded here."""
    keys, labels = [], []

    def data(label, contract, key):
        labels.append(label)
        keys.append(base64.b64encode(
            struct.pack(">ii", 6, 1) + contract_bytes(contract) + key
            + struct.pack(">i", 1)).decode())

    instance = struct.pack(">i", 20)
    for name, contract in spec["contracts"].items():
        data(f"{name}-instance", contract, instance)
    for name, digest in WASM.items():
        labels.append(f"{name}-code")
        keys.append(base64.b64encode(struct.pack(">i", 7)
                                     + bytes.fromhex(digest)).decode())
    kb = spec["contracts"]["karatbid"]
    u64 = lambda v: struct.pack(">iQ", 5, v)               # noqa: E731
    data("lot-1", kb, _enc_vec([_enc_symbol("Lot"), u64(1)]))
    for i in (1, 2):
        data(f"offer-{i}", kb, _enc_vec([_enc_symbol("Offer"), u64(i)]))
    data("batch-offers-1-0", kb,
         _enc_vec([_enc_symbol("BatchOffers"), u64(1), struct.pack(">iI", 3, 0)]))
    out = rpc("getLedgerEntries", {"keys": keys})
    found = {}
    for entry in out.get("entries") or []:
        found[labels[keys.index(entry["key"])]] = {
            "live_until_ledger": entry.get("liveUntilLedgerSeq"),
            "last_modified_ledger": entry.get("lastModifiedLedgerSeq")}
    return {"latest_ledger": out["latestLedger"],
            "entries": {label: found.get(label, "not returned") for label in labels}}


def collect(run_name, spec):
    price_raw, price_ts = spec["price_raw"], spec["price_ts"]
    txs, headers = [], {}
    for label, digest, ledger in spec["rows"]:
        got = rpc("getTransaction", {"hash": digest})
        hz = get(f"{HORIZON}/transactions/{digest}")
        check(got["status"] == "SUCCESS" and hz["successful"], f"{label} not successful")
        check(got["ledger"] == int(ledger) == hz["ledger"], f"{label} ledger moved")
        check(hz["hash"] == digest, f"{label} Horizon hash")
        txs.append({"label": label, "hash": digest, "ledger": got["ledger"],
                    "rpc_status": got["status"], "horizon_successful": hz["successful"],
                    "created_at": hz["created_at"], "fee_charged": int(hz["fee_charged"]),
                    "source_account": hz["source_account"],
                    "envelope_xdr": got.get("envelopeXdr"), "result_xdr": got.get("resultXdr"),
                    "result_meta_xdr": got.get("resultMetaXdr"),
                    "events": got.get("events")})
        if ledger not in headers:
            h = get(f"{HORIZON}/ledgers/{ledger}")
            check(h["sequence"] == int(ledger), f"ledger {ledger} sequence")
            headers[ledger] = {"header_xdr": h["header_xdr"], "closed_at": h["closed_at"],
                               "protocol_version": h["protocol_version"]}
    settle = [t for t in txs if t["label"] == "settle"][0]
    events = rpc("getEvents", {"startLedger": settle["ledger"],
                               "endLedger": settle["ledger"] + 1,
                               "filters": [{"type": "contract",
                                            "contractIds": [spec["contracts"]["testdollar"]]}]})
    kb = spec["contracts"]["karatbid"]
    mock, dollar = spec["contracts"]["labelled_mock"], spec["contracts"]["testdollar"]
    reads = {
        "config": cli_read(spec, kb, "config"),
        "get_lot_1": cli_read(spec, kb, "get_lot", "--lot_id", "1"),
        "get_offer_1": cli_read(spec, kb, "get_offer", "--offer_id", "1"),
        "get_offer_2": cli_read(spec, kb, "get_offer", "--offer_id", "2"),
        "batch_offers_1_0": cli_read(spec, kb, "batch_offers", "--lot_id", "1", "--batch_index", "0"),
        "best_offer_after_sale": cli_read(spec, kb, "best_offer", "--lot_id", "1", "--batch_index", "0"),
        "upgrade_nonce": cli_read(spec, kb, "upgrade_nonce"),
        "pending_upgrade": cli_read(spec, kb, "pending_upgrade"),
        "live_reference_at_collection": cli_read(spec, kb, "live_reference"),
        "mock_is_mock": cli_read(spec, mock, "is_mock"),
        "payout_owner": cli_read(spec, spec["contracts"]["payout_account"], "owner"),
    }
    balances = {n: cli_read(spec, dollar, "balance", "--id", a) for n, a in
                [("seller", spec["accounts"]["seller"]),
                 ("refiner_a", spec["accounts"]["refiner_a"]),
                 ("refiner_b", spec["accounts"]["refiner_b"]),
                 ("payout", spec["contracts"]["payout_account"]), ("karatbid", kb)]}
    effects = {}
    for t in txs:
        if canon(t["label"]) in ("settle", "withdraw", "mint-testdollar-b"):
            records = get(f"{HORIZON}/transactions/{t['hash']}/effects?limit=50") \
                ["_embedded"]["records"]
            effects[canon(t["label"])] = [{k: v for k, v in r.items() if k != "_links"}
                                          for r in records]
    manifest = {
        "what": "Public sanitised receipts for one 2026-12-16 controlled testnet "
                "journey. One settled batch, not 27 trades. Labelled mock, "
                "TESTDOLLAR has no value, upgrade proposed and cancelled, never "
                "run on chain. Collection time is separate from transaction time; "
                "reads and lifetimes are as of collection, and no present-day "
                "read stands in for an earlier state."
                + spec.get("collection_note", ""),
        "network_passphrase": PASSPHRASE, "rpc": RPC, "horizon": HORIZON,
        "collected_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "contracts": spec["contracts"], "accounts": spec["accounts"], "wasm": WASM,
        "dated_price": {"price_raw_8dp_usd_per_xaum_token": price_raw,
                        "timestamp": price_ts,
                        "bound": "dated mainnet read seeded into a labelled mock; "
                                 "the contract cannot authenticate a mock seed"},
        "transactions": txs, "ledger_headers": headers,
        "settle_events": events.get("events") or [],
        "effects": effects, "reads": reads,
        "balances_at_collection": {n: read_int(v, f"{n} balance")
                                   for n, v in balances.items()},
        "storage_lifetimes_at_collection": ttl_entries(spec),
    }
    if "summary_file" in spec:
        # The exact key set verify() requires for a run with a summary;
        # the original run carries none of these.
        manifest["run"] = run_name
        manifest["asset"] = {"code": "TESTDOLLAR",
                             "issuer": spec["accounts"]["admin"]}
        manifest["w_payout"] = reads["get_lot_1"]["payout_strkey"]
        raw = (ROOT / spec["summary_file"]).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == spec["summary_sha256"],
              "run summary digest moved")
        summary = load_strict_json(raw)
        hashes = [t["hash"] for t in summary["transactions"].values()]
        manifest["source_summary"] = {"file": spec["summary_file"],
                                      "sha256": spec["summary_sha256"]}
        manifest["transaction_count_reconciliation"] = {
            "named_transaction_rows": len(summary["transactions"]),
            "unique_transaction_hashes": len(set(hashes)),
            "ms_audit_lines": len(summary["ms_audit"].strip().splitlines()),
            "twenty_eighth_named_step": "duplicate_settle, refused in live-state "
                                        "simulation; a simulation is not an "
                                        "included transaction and has no hash",
        }
        manifest["summary_only"] = {
            "bound": "carried from the run summary; the pending state was "
                     "cancelled before collection and was not re-observed",
            "pending_upgrade_seen": summary["pending_upgrade_seen"],
            "duplicate_settle": summary["duplicate_settle"],
        }
    return manifest



LIVE_FIELDS = ("rpc_status", "rpc_ledger", "envelope_xdr", "result_xdr",
               "result_meta_xdr", "events", "horizon")


def live_check(m, spec, strict=False, rpc_fn=None, get_fn=None):
    """Compare saved bytes with public reads, field by field.

    Three outcomes are kept apart, because they mean different things:
    expired history (the transaction ledger is older than the oldest
    ledger the RPC still retains), a missing field or record inside
    retained history, and a mismatch. A mismatch always fails. Normal
    --live reports the coverage it actually got; --strict-live also
    fails unless every advertised field of every transaction was
    compared, so a quiet exit can never certify coverage it did not
    have. Metadata is compared by version, length and embedded events
    only, for the measured reason in the module docstring; that bound
    is named in the field name's own terms, not hidden.
    """
    rpc_fn = rpc_fn or rpc
    get_fn = get_fn or get
    health = rpc_fn("getHealth")
    oldest = health.get("oldestLedger")
    check(is_int(oldest), "RPC getHealth oldestLedger is not an integer")
    compared = {f: 0 for f in LIVE_FIELDS}
    expired, missing, mismatched = [], [], []
    for t in m["transactions"]:
        label = t["label"]
        got = rpc_fn("getTransaction", {"hash": t["hash"]})
        if got.get("status") == "NOT_FOUND":
            (expired if t["ledger"] < oldest else missing).append(
                f"{label}:rpc_transaction")
            continue
        if got.get("status") is None:
            missing.append(f"{label}:rpc_status")
        elif got["status"] != "SUCCESS":
            mismatched.append(f"{label}:rpc_status={got['status']}")
        else:
            compared["rpc_status"] += 1
        if not is_int(got.get("ledger")):
            missing.append(f"{label}:rpc_ledger")
        elif got["ledger"] != t["ledger"]:
            mismatched.append(f"{label}:rpc_ledger")
        else:
            compared["rpc_ledger"] += 1
        for live_key, saved_key in (("envelopeXdr", "envelope_xdr"),
                                    ("resultXdr", "result_xdr")):
            if got.get(live_key) is None:
                missing.append(f"{label}:{saved_key}")
            elif got[live_key] != t[saved_key]:
                mismatched.append(f"{label}:{saved_key}")
            else:
                compared[saved_key] += 1
        if got.get("events") is None:
            missing.append(f"{label}:events")
        elif got["events"] != t["events"]:
            mismatched.append(f"{label}:events")
        else:
            compared["events"] += 1
        if got.get("resultMetaXdr") is None:
            missing.append(f"{label}:result_meta_xdr")
        else:
            # Measured 2026-12-16: RPC metadata resource counters move
            # between reads of one transaction, so byte equality would be
            # a false test. Version, length and embedded events still bind.
            try:
                live_meta = strict_b64(got["resultMetaXdr"], "live metadata")
                saved_meta = strict_b64(t["result_meta_xdr"], "saved metadata")
                ok = len(live_meta) > 4 \
                    and struct.unpack(">i", live_meta[:4])[0] == 4 \
                    and len(live_meta) == len(saved_meta) \
                    and all(strict_b64(x, "event") in live_meta
                            for x in (t["events"]["transactionEventsXdr"] or [])
                            + [x for g in t["events"]["contractEventsXdr"] or []
                               for x in g])
            except Fail:
                ok = False
            if ok:
                compared["result_meta_xdr"] += 1
            else:
                mismatched.append(f"{label}:result_meta_xdr")
        try:
            hz = get_fn(f"{HORIZON}/transactions/{t['hash']}")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            (expired if t["ledger"] < oldest else missing).append(
                f"{label}:horizon")
            continue
        try:
            live_fee = read_int(hz.get("fee_charged"), "live fee")
        except Fail:
            live_fee = None
        if hz.get("successful") is True and is_int(hz.get("ledger")) \
                and hz["ledger"] == t["ledger"] and live_fee == t["fee_charged"] \
                and hz.get("hash", t["hash"]) == t["hash"]:
            compared["horizon"] += 1
        else:
            mismatched.append(f"{label}:horizon")
    out = {"compared_by_field": compared, "expired": expired,
           "missing": missing, "mismatched": mismatched,
           "oldest_retained_ledger": oldest,
           "transactions": len(m["transactions"])}
    check(not mismatched,
          f"live mismatch (not missing, not expired): {', '.join(mismatched)}")
    if strict:
        short = {f: n for f, n in compared.items()
                 if n != len(m["transactions"])}
        check(not expired and not missing and not short,
              "strict live coverage incomplete: "
              f"expired={expired or 'none'} missing={missing or 'none'} "
              f"compared_by_field={compared} of {len(m['transactions'])}")
    return out


# ---------------------------------------------------------------- self-test
def mutations(m):
    """Changes independent reviews once saw accepted, plus controls."""
    def tx(d, label):
        return [t for t in d["transactions"] if canon(t["label"]) == label][0]

    def bad_b64(d, label, key):
        tx(d, label)[key] = base64.b64encode(b"\x00" * 24).decode()

    out = {}

    def add(name, fn):
        d = copy.deepcopy(m)
        fn(d)
        out[name] = d

    add("invalid settle envelope", lambda d: bad_b64(d, "settle", "envelope_xdr"))
    add("invalid settle result", lambda d: bad_b64(d, "settle", "result_xdr"))
    add("null settle metadata",
        lambda d: tx(d, "settle").__setitem__("result_meta_xdr", None))
    add("empty matching header",
        lambda d: d["ledger_headers"][str(tx(d, "settle")["ledger"])]
        .__setitem__("header_xdr", ""))
    add("unrelated event transaction hash",
        lambda d: d["settle_events"][0].__setitem__("txHash", tx(d, "withdraw")["hash"]))

    def wrong_receiver(d):
        topic = d["settle_events"][0]["topic"]
        raw = bytearray(base64.b64decode(topic[2]))
        raw[-1] ^= 1
        topic[2] = base64.b64encode(bytes(raw)).decode()
    add("wrong receiver topic", wrong_receiver)
    add("open batch",
        lambda d: d["reads"]["get_lot_1"]["batches"][0].__setitem__("status", "Open"))
    add("different winning buyer",
        lambda d: d["reads"]["get_offer_2"].__setitem__(
            "buyer", d["accounts"]["refiner_a"]))
    add("different payout bps",
        lambda d: d["reads"]["get_offer_2"].__setitem__("payout_bps", 9300))
    add("pending upgrade",
        lambda d: d["reads"].__setitem__(
            "pending_upgrade", {"eta": 1, "wasm_hash": WASM["karatbid"]}))
    add("nonzero payout balance",
        lambda d: d["balances_at_collection"].__setitem__("payout", 1))
    add("different payout owner",
        lambda d: d["reads"].__setitem__("payout_owner", d["accounts"]["admin"]))
    add("missing effects", lambda d: d.__setitem__("effects", {}))
    add("missing settlement fee", lambda d: tx(d, "settle").pop("fee_charged"))
    # Controls the earlier verifier already refused; they must stay refused.
    add("control: changed listed hash",
        lambda d: tx(d, "settle").__setitem__("hash", "0" * 64))
    add("control: different passphrase",
        lambda d: d.__setitem__("network_passphrase",
                               "Public Global Stellar Network ; September 2015"))

    def amount_plus_one(d):
        raw = bytearray(base64.b64decode(d["settle_events"][0]["value"]))
        # i128 amount sits before the to_muxed_id symbol; raise its low byte
        # only where no carry is needed in these records, else flip a byte.
        at = raw.find(b"to_muxed_id")
        raw[at - 9] = (raw[at - 9] + 1) % 256
        d["settle_events"][0]["value"] = base64.b64encode(bytes(raw)).decode()
    add("control: event amount changed", amount_plus_one)
    add("trailing envelope bytes",
        lambda d: tx(d, "settle").__setitem__(
            "envelope_xdr",
            base64.b64encode(base64.b64decode(tx(d, "settle")["envelope_xdr"])
                             + b"\0" * 4).decode()))
    add("header sequence swapped",
        lambda d: d["ledger_headers"].__setitem__(
            str(tx(d, "settle")["ledger"]),
            d["ledger_headers"][str(tx(d, "withdraw")["ledger"])]))
    add("fee row raised",
        lambda d: tx(d, "settle").__setitem__("fee_charged",
                                             tx(d, "settle")["fee_charged"] + 1))
    # 2026-12-16 regrade, section 3: each variation it saw accepted by
    # the internal verifier, one change at a time.
    add("2001 collection date",
        lambda d: d.__setitem__("collected_at_utc", "2001-01-01T00:00:00Z"))
    add("arbitrary event id",
        lambda d: d["settle_events"][0].__setitem__(
            "id", "0000000000000000001-0000000000"))
    add("arbitrary credit effect id",
        lambda d: d["effects"]["settle"][1].__setitem__(
            "id", "0000000000000000001-0000000002"))
    add("arbitrary effect paging token",
        lambda d: d["effects"]["withdraw"][0].__setitem__("paging_token", "1-1"))
    add("changed event transaction index",
        lambda d: d["settle_events"][0].__setitem__(
            "transactionIndex", d["settle_events"][0]["transactionIndex"] + 1))
    add("boolean upgrade nonce",
        lambda d: d["reads"].__setitem__("upgrade_nonce", True))
    add("boolean payout balance",
        lambda d: d["balances_at_collection"].__setitem__("payout", False))
    add("boolean batch offer id",
        lambda d: d["reads"].__setitem__("batch_offers_1_0", [True, 2]))
    add("float fee",
        lambda d: tx(d, "settle").__setitem__(
            "fee_charged", float(tx(d, "settle")["fee_charged"])))
    add("implausible offer modification ledger",
        lambda d: d["storage_lifetimes_at_collection"]["entries"]["offer-1"]
        .__setitem__("last_modified_ledger", 1))
    add("offer modified after its last writer",
        lambda d: d["storage_lifetimes_at_collection"]["entries"]["offer-1"]
        .__setitem__("last_modified_ledger",
                     d["storage_lifetimes_at_collection"]["latest_ledger"]))
    add("collection ledger before the journey",
        lambda d: d["storage_lifetimes_at_collection"].__setitem__(
            "latest_ledger", tx(d, "settle")["ledger"] - 1))
    if "summary_only" in m:
        add("omitted summary-only section", lambda d: d.pop("summary_only"))
        add("summary-only field not in its source",
            lambda d: d["summary_only"].__setitem__(
                "duplicate_settle", "refused somewhere else"))
        add("reconciliation count moved",
            lambda d: d["transaction_count_reconciliation"].__setitem__(
                "unique_transaction_hashes", 26))
    else:
        add("invented summary-only section",
            lambda d: d.__setitem__("summary_only", {}))
    return out


def live_fixture_test(name, spec, m):
    """Offline fixtures: expired, missing and mismatch stay apart."""
    rows = {t["hash"]: t for t in m["transactions"]}

    def fake(oldest, drop=None, change=None, found=True):
        def rpc_fn(method, params=None):
            if method == "getHealth":
                return {"oldestLedger": oldest}
            t = rows[params["hash"]]
            if not found:
                return {"status": "NOT_FOUND"}
            got = {"status": "SUCCESS", "ledger": t["ledger"],
                   "envelopeXdr": t["envelope_xdr"], "resultXdr": t["result_xdr"],
                   "resultMetaXdr": t["result_meta_xdr"], "events": t["events"]}
            if drop:
                got.pop(drop)
            if change:
                got[change] = base64.b64encode(b"other").decode()
            return got

        def get_fn(url):
            t = rows[url.rsplit("/", 1)[1]]
            return {"successful": True, "ledger": t["ledger"],
                    "fee_charged": str(t["fee_charged"]), "hash": t["hash"]}
        return rpc_fn, get_fn

    n = len(m["transactions"])
    rpc_fn, get_fn = fake(1)
    full = live_check(m, spec, strict=True, rpc_fn=rpc_fn, get_fn=get_fn)
    check(all(v == n for v in full["compared_by_field"].values()),
          "strict fixture coverage")
    # Every reply NOT_FOUND, ledgers older than retention: expired,
    # zero compared, and strict mode refuses it by that name.
    rpc_fn, get_fn = fake(max(t["ledger"] for t in rows.values()) + 1, found=False)
    gone = live_check(m, spec, rpc_fn=rpc_fn, get_fn=get_fn)
    check(len(gone["expired"]) == n and not gone["missing"]
          and not any(gone["compared_by_field"].values()), "expired fixture")
    for kwargs, word in ((dict(strict=True, rpc_fn=rpc_fn, get_fn=get_fn), "expired"),):
        try:
            live_check(m, spec, **kwargs)
        except Fail as e:
            check(word in str(e), "strict expired wording")
        else:
            raise Fail("strict live accepted expired history")
    # NOT_FOUND inside retained history is missing, not expired.
    rpc_fn, get_fn = fake(1, found=False)
    absent = live_check(m, spec, rpc_fn=rpc_fn, get_fn=get_fn)
    check(len(absent["missing"]) == n and not absent["expired"], "missing fixture")
    # A dropped field is a named gap even though the rest compares;
    # strict mode refuses, normal mode reports it by field.
    rpc_fn, get_fn = fake(1, drop="envelopeXdr")
    partial = live_check(m, spec, rpc_fn=rpc_fn, get_fn=get_fn)
    check(partial["compared_by_field"]["envelope_xdr"] == 0
          and partial["compared_by_field"]["result_xdr"] == n
          and len(partial["missing"]) == n, "missing field fixture")
    try:
        live_check(m, spec, strict=True, rpc_fn=rpc_fn, get_fn=get_fn)
    except Fail as e:
        check("missing" in str(e), "strict missing wording")
    else:
        raise Fail("strict live accepted a missing field")
    rpc_fn, get_fn = fake(1, drop="events")
    check(live_check(m, spec, rpc_fn=rpc_fn,
                     get_fn=get_fn)["compared_by_field"]["events"] == 0,
          "absent events went uncounted")
    # A mismatch fails in normal mode too, under its own name.
    rpc_fn, get_fn = fake(1, change="envelopeXdr")
    try:
        live_check(m, spec, rpc_fn=rpc_fn, get_fn=get_fn)
    except Fail as e:
        check("mismatch" in str(e), "mismatch wording")
    else:
        raise Fail("live accepted a changed envelope")
    return "live fixtures: full strict, expired, missing record, " \
           "missing field, absent events and mismatch kept apart"


def self_test(name, spec, m):
    verify(m, name, spec)
    # Duplicate JSON keys are a bytes-level change no in-memory
    # mutation can express.
    try:
        load_strict_json('{"a": 1, "a": 2}')
    except Fail:
        pass
    else:
        raise Fail("duplicate JSON key accepted")
    refused = []
    for label, changed in mutations(m).items():
        try:
            verify(changed, name, spec)
        except (Fail, KeyError, TypeError, IndexError, ValueError) as e:
            refused.append(f"{label} ({e})" if str(e) else label)
            continue
        raise Fail(f"{name}: mutation accepted: {label}")
    print(f"{name}: self-test ok, unmutated record accepted and {len(refused)} "
          f"mutations refused, duplicate JSON keys refused")
    for r in refused:
        print(f"  refused: {r}")
    print(f"  {live_fixture_test(name, spec, m)}")


def load_run(name, spec):
    path = ROOT / spec["file"]
    check(path.exists(), f"{name} manifest is missing at {spec['file']}")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if spec.get("sha256"):
        check(digest == spec["sha256"],
              f"{name} file digest {digest} is not the pinned {spec['sha256']}")
    return load_strict_json(raw), digest


def report(name, spec, m, digest, facts, live):
    print(f"[{name}] saved record: {spec['file']} sha256={digest} "
          f"collected {facts['collected_at_utc']}, 27 named rows, 27 unique hashes")
    print(f"[{name}] signed intent: 27 envelopes decoded strictly, hashes "
          f"recomputed, source signatures verified, buyer W authorisation "
          f"verified; reference={facts['reference']} net_a={facts['net_a']} "
          f"net_b={facts['net_b']} derived from signed arguments")
    print(f"[{name}] observed outcomes: results, fees (total "
          f"{facts['total_fee']} testnet stroops), protocol-30 headers "
          f"({facts['chained_headers']} adjacent pairs chained), unique W "
          f"transfer event to_muxed_id=1, effects, Sold/Settled reads, "
          f"balances, nonce 1, no pending upgrade, lifetimes; "
          f"{facts['live_reference']}")
    if live is None:
        print(f"[{name}] live re-check: not run (offline); use --live")
    else:
        fields = ", ".join(f"{f} {n}/{live['transactions']}"
                           for f, n in live["compared_by_field"].items())
        print(f"[{name}] live re-check by field: {fields}; "
              f"oldest retained ledger {live['oldest_retained_ledger']}; "
              f"expired: {', '.join(live['expired']) or 'none'}; "
              f"missing: {', '.join(live['missing']) or 'none'}; "
              f"mismatched: none (a mismatch fails); metadata by "
              f"version, length and embedded events only")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--run", choices=[*RUNS, "all"], default="all")
    ap.add_argument("--collect", choices=list(RUNS),
                    help="read-only collection of one run to a new file")
    ap.add_argument("--output", help="collection destination; must not exist")
    ap.add_argument("--live", action="store_true",
                    help="read-only live re-check, coverage by field")
    ap.add_argument("--strict-live", action="store_true",
                    help="live re-check that also fails on expired or "
                         "missing fields")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.collect:
        name, spec = args.collect, RUNS[args.collect]
        out = Path(args.output) if args.output else ROOT / spec["file"]
        check(not out.exists(),
              f"{out} already exists; collection never overwrites a receipt "
              f"(name a new dated --output)")
        manifest = collect(name, spec)
        facts = verify(manifest, name, spec)      # validate before preserving
        text = json.dumps(manifest, indent=1) + "\n"
        check(verify(load_strict_json(text), name, spec) == facts,
              "staged bytes do not re-verify")
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x") as f:                  # exclusive: still no overwrite
            f.write(text)
        print(f"collected and validated {out} ({out.stat().st_size} bytes) "
              f"sha256={hashlib.sha256(text.encode()).hexdigest()}")
        return

    names = list(RUNS) if args.run == "all" else [args.run]
    for name in names:
        spec = RUNS[name]
        m, digest = load_run(name, spec)
        if args.self_test:
            self_test(name, spec, m)
            continue
        facts = verify(m, name, spec)
        report(name, spec, m, digest, facts,
               live_check(m, spec, strict=args.strict_live)
               if args.live or args.strict_live else None)


if __name__ == "__main__":
    try:
        main()
    except Fail as e:
        print(f"verification failed: {e}", file=sys.stderr)
        sys.exit(1)

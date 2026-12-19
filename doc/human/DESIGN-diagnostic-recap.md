Taxonomy of anomalies
Internal detection

    Masked rules: The rule will not match any packets and action defined by the rule will never be taken.

    Shadowing: The rule has been defined to accept/deny some packets which have been denied/accepted by preceding rules.

    Redundancy: All the packets have been accepted/denied by preceding rules or will not take this path.

    Redundancy and correlation: Part of the packets for this rule have been denied/accepted. Others are either accepted/denied or will not take this path.

    Partially masked rules: The rule matches some packets that have already been matched.

    Correlation: Part of the packets supposed to be accepted/denied by the rule have been denied/accepted by preceding rules.

    Generalization: The rule is a generalization of preceding rules since preceding rules match a subset of the current rule but have a different action.

    Redundant: If preceding rules are removed, all the packets that match preceding rules can still be accepted/denied by the current rule. Therefore, preceding rules are redundant.

Distributed detection

    Shadowing: The rule is shadowed by upstream ACLs. It tries to accept some packets that are blocked on all reachable path.
    Raised security level: The rule probably reveals a raised security level. Certain packets might be allowed to access part of the network path but not to the end of this path.
    Redundant: The rule is probably a redundancy since the packets supposed to be denied will not reach this ACL anyway. However, multiple lines of defense are often encouraged in practice to increase overall security level.
    Correlation: The rule is probably an overlapping rule. Part of the packets intend to be accepted/denied by this rule have been denied/accepted by upstream ACLs.

Internal detection

You can launch the internal detection of a firewall by clicking on it Right click → Detect anomaly.

The internal detection will take each ACL of the firewall individually and will check for anomalies between the rules. The 'Deep search' option enables you to have all blamed rules on an anomaly. However, this option will take too much time to perform.
Distributed detection

You can launch the distributed detection of all firewalls by clicking on the menu Audit → Distributed detection.

The distributed detection will construct rooted tree for each pair of network and will check for anomalies along the path. The 'Deep search' option enables you to have all blamed rules on an anomaly. However, this option will take too much time to perform. 

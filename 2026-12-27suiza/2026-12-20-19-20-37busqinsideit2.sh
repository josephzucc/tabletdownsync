ex="python insit.py bajar \"\${file}\"";dest1 busqinsideit.log;logbusqinsideit=$d;while read -r file;do eval "$ex" >>$logbusqinsideit 2>&1;done < <( cat 2026-12-20-19-15-45listabusq.txt )

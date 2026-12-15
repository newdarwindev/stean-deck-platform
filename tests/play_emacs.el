;;; play_emacs.el --- Play each exported fixture in isolation -*- lexical-binding: t; -*-
(require 'cl-lib)

(defun stean-test-search (available n target rule)
  (if (= n 1)
      (cl-loop for a in available
               when (= (funcall rule (list a)) target) return (list a))
    (cl-loop for a in available
             for found = (stean-test-search
                          (remove a available) (1- n) target
                          (lambda (xs) (funcall rule (cons a xs))))
             when found return (cons a found))))

(defun stean-test-all (cases suffix)
  (random "Stean")
  (dolist (entry cases)
    (pcase-let* ((`(,name ,kind ,path) entry)
                 (prefix (concat "stean-" name "-")))
      (load (expand-file-name (concat name suffix)) nil t t)
      (with-current-buffer (window-buffer)
        (cl-labels ((sym (part) (intern (concat prefix part)))
                    (value (part) (symbol-value (sym part)))
                    (v (key) (plist-get (value "state") key))
                    (step-key (key) (funcall (sym "step") key))
                    (use-key (key) (call-interactively (key-binding (kbd key))))
                    (select (index cols)
                      (dotimes (_ (mod (- index (v :cursor)) cols)) (step-key 'right))
                      (dotimes (_ (max 0 (- (/ index cols) (/ (v :cursor) cols)))) (step-key 'down))
                      (dotimes (_ (max 0 (- (/ (v :cursor) cols) (/ index cols)))) (step-key 'up))
                      (cl-assert (= index (v :cursor)))
                      (use-key "SPC")))
          (let ((before (copy-tree (value "state") t)))
            (use-key "<right>")
            (cl-assert (not (equal before (value "state"))))
            (use-key "u")
            (cl-assert (equal before (value "state"))))
          (pcase kind
            ('pour (dolist (index path) (select index 3)))
            ('trails (mapc #'step-key path))
            ('duel
             (dotimes (_ 24)
               (unless (v :finished)
                 (let ((best (aref (v :best) (v :left))))
                   (cl-assert best)
                   (select (cl-position best (value "options")) 3)))))
            ('pick
             (let ((xs (stean-test-search (v :tiles) (v :size) (v :target) (sym "value"))))
               (dolist (n xs) (select (cl-position n (v :tiles)) 3))))
            ('weave
             (let ((board (apply #'concat (value "config"))))
               (dotimes (i 25)
                 (when (= ?1 (aref board i)) (select i 5)))))
            ('word
             (let* (scramble
                    (record (lambda (index &optional inverse)
                              (when inverse (push index scramble)))))
               (advice-add (sym "rotate") :before record)
               (unwind-protect (use-key "r") (advice-remove (sym "rotate") record))
               (dolist (i scramble)
                 (unless (v :finished) (select i (length (value "config"))))))))
          (cl-assert (eq 'won (v :finished)) nil "Did not finish %s" name)
          (use-key "r")
          (cl-assert (and (= 0 (v :turn)) (null (v :finished))))
          (let ((buf (current-buffer)))
            (use-key "q")
            (cl-assert (not (buffer-live-p buf))))
          (princ (concat "PASS " name "\n")))))))

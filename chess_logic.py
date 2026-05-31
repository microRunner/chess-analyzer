import chess
import chess.pgn
import datetime

class ChessGameTracker:
    def __init__(self):
        self.board = chess.Board()
        self.move_history = []  # List of chess.Move objects
        self.game = chess.pgn.Game()
        self.game.headers["Event"] = "Physical Chess Analyzer Match"
        self.game.headers["Date"] = datetime.date.today().strftime("%Y.%m.%d")
        self.node = self.game
        self.is_flipped = False  # Automatically locks in True if board orientation is inverted


    def get_board_state(self):
        """Returns the current FEN string representing the board state."""
        return self.board.fen()

    def get_legal_moves(self):
        """Returns a list of legal moves in UCI format (e.g. 'e2e4')."""
        return [move.uci() for move in self.board.legal_moves]

    def get_expected_changes(self, move):
        """
        Determines which squares are expected to change visually for a given legal move.
        Returns a set of square indices (0-63).
        """
        changes = {move.from_square, move.to_square}
        
        # 1. Handle Castling (King and Rook both move)
        if self.board.is_castling(move):
            if move.to_square == chess.G1:  # White Kingside
                changes.update({chess.F1, chess.H1})
            elif move.to_square == chess.C1:  # White Queenside
                changes.update({chess.D1, chess.A1})
            elif move.to_square == chess.G8:  # Black Kingside
                changes.update({chess.F8, chess.H8})
            elif move.to_square == chess.C8:  # Black Queenside
                changes.update({chess.D8, chess.A8})
                
        # 2. Handle En Passant (Moving pawn, destination square, and captured pawn square)
        elif self.board.is_en_passant(move):
            # The captured pawn is on the same file as the destination square,
            # but on the rank of the starting square.
            captured_square = chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
            changes.add(captured_square)
            
        return changes

    def flip_square_name(self, sq):
        """Converts an algebraic square name (e.g. 'e2') to its 180-degree inverted equivalent ('d7')."""
        file_char = chr(ord('h') - (ord(sq[0]) - ord('a')))
        rank_char = str(9 - int(sq[1]))
        return file_char + rank_char

    def detect_and_apply_move(self, changed_squares_set):
        """
        Compares the physically detected changed squares with legal chess moves.
        `changed_squares_set` is a set of algebraic notations (e.g., {'e2', 'e4'}).
        Returns (success_boolean, move_san, fen)
        """
        # Try both standard and flipped orientations if we haven't decided the orientation yet
        orientations_to_try = [False]
        if not self.move_history:  # First move of the game: try standard, and fallback to flipped
            orientations_to_try = [False, True]
        else:
            orientations_to_try = [self.is_flipped]

        for orientation in orientations_to_try:
            # Apply flip mapping if required
            current_squares = set()
            for sq in changed_squares_set:
                if orientation:
                    current_squares.add(self.flip_square_name(sq))
                else:
                    current_squares.add(sq)

            # Convert algebraic sets to chess square index sets
            detected_indices = set()
            for sq in current_squares:
                try:
                    detected_indices.add(chess.parse_square(sq.lower()))
                except ValueError:
                    continue

            best_move = None
            best_overlap_score = -999.0
            
            # Score each legal move based on overlap with detected changed squares
            for move in self.board.legal_moves:
                expected_indices = self.get_expected_changes(move)
                
                # Check if both key squares (departure and arrival) are in the detected changes
                has_from = move.from_square in detected_indices
                has_to = move.to_square in detected_indices
                
                # Intersection: squares that are both detected and expected
                overlap = detected_indices.intersection(expected_indices)
                # Difference: extra squares detected or expected squares missed
                symmetric_diff = detected_indices.symmetric_difference(expected_indices)
                
                # Score formula:
                # - Base overlap size
                # - Light penalty (0.1) for extra/missing squares so shadows/hands do not break a match
                # - Massive bonus (+50) if BOTH departure and arrival squares are successfully detected
                score = len(overlap) - 0.1 * len(symmetric_diff)
                if has_from and has_to:
                    score += 50.0
                
                # We require at least some minimum overlap (e.g., either start or end square must be involved)
                if has_from or has_to:
                    if score > best_overlap_score:
                        best_overlap_score = score
                        best_move = move

            # Threshold check: A valid match must have a positive score showing key overlap
            if best_move and best_overlap_score >= 10.0:

                # If we detected a valid move in the flipped orientation on move 1, lock it in!
                if not self.move_history and orientation:
                    self.is_flipped = True
                    print("BOARD ORIENTATION DETECTED: 180-degree Flipped Board (Camera is at Black's perspective).")
                
                move_san = self.board.san(best_move)
                self.board.push(best_move)
                self.move_history.append(best_move)
                self.node = self.node.add_main_variation(best_move)
                return True, move_san, self.board.fen()
        
        return False, None, self.board.fen()


    def undo_last_move(self):
        """Undoes the last move, returning the new board FEN."""
        if self.move_history:
            self.board.pop()
            self.move_history.pop()
            # Rebuild PGN tree
            self.game = chess.pgn.Game()
            self.game.headers["Event"] = "Physical Chess Analyzer Match"
            self.game.headers["Date"] = datetime.date.today().strftime("%Y.%m.%d")
            self.node = self.game
            for move in self.move_history:
                self.node = self.node.add_main_variation(move)
            return True, self.board.fen()
        return False, self.board.fen()

    def get_pgn(self):
        """Returns the complete PGN representation of the game."""
        return str(self.game)
